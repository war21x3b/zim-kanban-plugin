
# Copyright 2026

'''Kanban board side pane widget.

The board shows checkbox tasks from all pages in columns that are defined
by tags (see the plugin preferences). The column whose tag equals the
configured "done" tag (default "done") shows completed tasks. The Inbox
column shows tasks without a column tag and can be renamed or hidden.
Cards can be dragged from one column to another, which updates the tag
and/or the checkbox state in the source page.
'''

import logging
import sqlite3
import re
import hashlib

from gi.repository import Gtk
from gi.repository import Gdk
from gi.repository import GObject
from gi.repository import Pango

from zim.notebook import Path
from zim.gui.widgets import WindowSidePaneWidget, ScrolledWindow, encode_markup_text

from .editing import move_task_to_column


logger = logging.getLogger('zim.plugins.zim_kanban')

# Model columns
TASKID_COL = 0
DESC_COL = 1
PAGE_COL = 2
COLOR_COL = 3
PAGE_DISP_COL = 4

CARD_TARGET_NAME = 'application/x-zim-kanban-card'

# Project markers: a prefix like "[Project] task text" at the start of a
# card colors the card background. The color is derived deterministically
# from the marker text, so equal markers always share a color.
PROJECT_RE = re.compile(r'^\[([^\[\]]+)\]')

# Pastel palette, tuned for dark text on top
PROJECT_COLORS = [
	'#F9D5D5', '#DCEBCE', '#D3E5F5', '#FDF3C7', '#E6D9F2',
	'#FFE3C2', '#D2F0EA', '#F2DCE4', '#E4F2D2', '#D9D9F3',
]


def project_color(description):
	'''Return a background color for a card description or C{None}

	Uses the "[marker]" prefix of the description; the same marker text
	always maps to the same color.
	'''
	m = PROJECT_RE.match(description or '')
	if m is None:
		return None
	key = m.group(1).strip().lower()
	if not key:
		return None
	index = int(hashlib.md5(key.encode('utf-8')).hexdigest(), 16) % len(PROJECT_COLORS)
	return PROJECT_COLORS[index]


class KanbanCardTreeView(Gtk.TreeView):

	__gsignals__ = {
		'card-dropped': (GObject.SignalFlags.RUN_LAST, None, (int,)),
	}

	def __init__(self):
		model = Gtk.ListStore(int, str, str, str, str)
		Gtk.TreeView.__init__(self, model)
		self.set_headers_visible(False)
		self.set_has_tooltip(True)
		self.get_selection().set_mode(Gtk.SelectionMode.SINGLE)

		# Task text gets all available space and is ellipsized at the end;
		# the page name is shown small and dimmed on the right
		cell = Gtk.CellRendererText()
		cell.set_property('ellipsize', Pango.EllipsizeMode.END)
		column = Gtk.TreeViewColumn(_('Task'), cell, text=DESC_COL) # T: column header
		column.set_expand(True)
		column.set_cell_data_func(cell, self._cell_data_func)
		self.append_column(column)

		page_cell = Gtk.CellRendererText()
		page_cell.set_property('scale', 0.8)
		page_cell.set_property('foreground', 'gray')
		page_cell.set_property('ellipsize', Pango.EllipsizeMode.END)
		page_cell.set_property('width-chars', 8)
		page_cell.set_property('max-width-chars', 8)
		column.pack_start(page_cell, False)
		column.add_attribute(page_cell, 'text', PAGE_DISP_COL)
		column.set_cell_data_func(page_cell, self._cell_data_func)

		targets = [Gtk.TargetEntry.new(CARD_TARGET_NAME, Gtk.TargetFlags.SAME_APP, 0)]
		self.enable_model_drag_source(Gdk.ModifierType.BUTTON1_MASK, targets, Gdk.DragAction.MOVE)
		self.enable_model_drag_dest(targets, Gdk.DragAction.MOVE)
		self.connect('drag-motion', self.on_drag_motion)
		self.connect('drag-data-get', self.on_drag_data_get)
		self.connect('drag-data-received', self.on_drag_data_received)
		self.connect('drag-data-delete', self.on_drag_data_delete)
		self.connect('query-tooltip', self.on_query_tooltip)

	def on_query_tooltip(self, treeview, x, y, keyboard, tooltip):
		if keyboard:
			model, iter = treeview.get_selection().get_selected()
			if iter is None:
				return False
		else:
			pos = treeview.get_path_at_pos(x, y)
			if pos is None:
				return False
			iter = treeview.get_model().get_iter(pos[0])
		model = treeview.get_model()
		pagename = model.get_value(iter, PAGE_COL)
		description = model.get_value(iter, DESC_COL)
		if pagename:
			tooltip.set_text('%s\n%s' % (description, pagename))
		else:
			tooltip.set_text(description)
		return True

	def _cell_data_func(self, column, cell, model, iter, data):
		color = model.get_value(iter, COLOR_COL)
		if color:
			cell.set_property('background', color)
		else:
			cell.set_property('background-set', False)

	def on_drag_motion(self, treeview, context, x, y, time):
		for atom in context.list_targets():
			if atom.name() == CARD_TARGET_NAME:
				Gdk.drag_status(context, Gdk.DragAction.MOVE, time)
				return True
		return False

	def on_drag_data_get(self, treeview, context, selection_data, info, time):
		model, iter = treeview.get_selection().get_selected()
		if iter is not None:
			task_id = model.get_value(iter, TASKID_COL)
			selection_data.set(selection_data.get_target(), 8, str(task_id).encode('utf-8'))

	def on_drag_data_received(self, treeview, context, x, y, selection_data, info, time):
		try:
			task_id = int(selection_data.get_data().decode('utf-8'))
		except (ValueError, UnicodeDecodeError):
			return
		self.emit('card-dropped', task_id)
		Gtk.drag_finish(context, True, False, time)

	def on_drag_data_delete(self, treeview, context):
		# We do not want the default handler to remove the row from the
		# model - the board is refreshed from the index instead
		treeview.stop_emission_by_name('drag-data-delete')


class KanbanColumn(Gtk.VBox):

	__gsignals__ = {
		'card-dropped': (GObject.SignalFlags.RUN_LAST, None, (int,)),
	}

	def __init__(self, name, tag, open_page_callback):
		Gtk.VBox.__init__(self)
		self.name = name
		self.tag = tag # None means the "Inbox" column for tasks without column tag
		self._open_page_callback = open_page_callback

		label = Gtk.Label()
		label.set_markup('<b>%s</b>' % encode_markup_text(name))
		self.pack_start(label, False, True, 0)

		self.treeview = KanbanCardTreeView()
		self.treeview.connect('card-dropped', self.on_card_dropped)
		self.treeview.connect('row-activated', self.on_row_activated)
		self.add(ScrolledWindow(self.treeview, shadow=Gtk.ShadowType.IN))

	def on_card_dropped(self, treeview, task_id):
		self.emit('card-dropped', task_id)

	def on_row_activated(self, treeview, path, column):
		model = treeview.get_model()
		pagename = model[path][PAGE_COL]
		if not pagename:
			return
		self._open_page_callback(Path(pagename))

	def set_cards(self, rows):
		model = self.treeview.get_model()
		model.clear()
		for task_id, description, pagename in rows:
			if not pagename:
				continue
			short_page = pagename.split(':')[-1] # last part of "Parent:Child"
			model.append((task_id, description, pagename,
				project_color(description), short_page))


class KanbanBoardWidget(Gtk.HBox, WindowSidePaneWidget):

	title = _('_Kanban') # T: tab label for side pane

	def __init__(self, notebook, navigation, uistate):
		Gtk.HBox.__init__(self)
		self.notebook = notebook
		self.navigation = navigation
		self.uistate = uistate
		self.set_spacing(6)
		self.set_border_width(3)
		self._columns = [] # list of KanbanColumn
		self._inbox_column = None
		self._done_column = None
		self._done_tag = 'done'
		self._columns_config = None

	def _open_page(self, path):
		if self.navigation is not None:
			self.navigation.open_page(path)

	def set_columns(self, columns_string, inbox_name='Inbox',
					show_inbox=True, done_tag='done'):
		config = (columns_string, inbox_name, bool(show_inbox), done_tag)
		if config == self._columns_config:
			return
		self._columns_config = config
		self._done_tag = (done_tag or '').strip()

		for child in self.get_children():
			self.remove(child)
		self._columns = []
		self._inbox_column = None
		self._done_column = None

		if show_inbox:
			# T: column name for tasks without column tag
			self._inbox_column = KanbanColumn(
				inbox_name or _('Inbox'), None, self._open_page)
			self._columns.append(self._inbox_column)
		for name, tag in parse_columns(columns_string):
			self._columns.append(KanbanColumn(name, tag, self._open_page))

		for column in self._columns:
			if column.tag and self._done_tag \
			and column.tag.lower() == self._done_tag.lower():
				self._done_column = column
			column.connect('card-dropped', self.on_card_dropped)
			self.pack_start(column, True, True, 0)

		self.show_all()
		self.refresh()

	def _list_tasks(self):
		db = self.notebook.index._db
		try:
			return db.execute(
				'SELECT tasklist.id, tasklist.description, tasklist.tags, '
				'tasklist.status, pages.name '
				'FROM tasklist LEFT JOIN pages ON tasklist.source = pages.id '
				'WHERE pages.name IS NOT NULL '
				'ORDER BY tasklist.id'
			).fetchall()
		except sqlite3.OperationalError:
			return [] # tasklist table not initialized yet

	def refresh(self, *a):
		rows = self._list_tasks()
		cards = {column: [] for column in self._columns}
		orphans = 0
		unplaced = 0
		for row in rows:
			pagename = row['name']
			if not pagename:
				orphans += 1
				continue
			done = bool(row['status'])
			if done:
				target = self._done_column
			else:
				tags = {t.lower() for t in (row['tags'] or '').split(',') if t}
				target = self._inbox_column
				for column in self._columns:
					if column is self._done_column or not column.tag:
						continue
					if column.tag.lower() in tags:
						target = column
						break
			if target is None:
				unplaced += 1
				continue
			cards[target].append((row['id'], row['description'], pagename))

		if orphans:
			logger.warning(
				'Kanban: skipped %i task(s) with no source page '
				'(inconsistent index)', orphans
			)
		if unplaced:
			logger.debug(
				'Kanban: %i task(s) not shown (no matching column)', unplaced
			)

		for column, cards_in_column in cards.items():
			column.set_cards(cards_in_column)

	def on_card_dropped(self, column, task_id):
		db = self.notebook.index._db
		try:
			row = db.execute(
				'SELECT tasklist.*, pages.name AS pagename FROM tasklist '
				'LEFT JOIN pages ON pages.id = tasklist.source WHERE tasklist.id = ?',
				(task_id,)
			).fetchone()
		except sqlite3.OperationalError:
			return

		if row is None:
			return

		if not row['pagename']:
			logger.warning(
				'Kanban: cannot move task %s: no source page (inconsistent index)',
				task_id
			)
			return

		done = bool(row['status'])
		is_done_column = column is self._done_column

		if is_done_column and done:
			return # already done

		new_state = None
		if is_done_column and not done:
			new_state = True
		elif not is_done_column and done:
			new_state = False

		column_tags = [c.tag for c in self._columns if c.tag]

		old_tag = self._old_tag_for_row(row, column_tags)

		# The tag of the target column; None for the Inbox column.
		new_tag = column.tag

		if old_tag == new_tag and new_state is None:
			return # nothing to do

		move_task_to_column(
			self.notebook, row['pagename'], row['description'],
			row['tags'], old_tag, new_tag, new_state, column_tags
		)

	def _old_tag_for_row(self, row, column_tags):
		tags = {t.lower(): t for t in (row['tags'] or '').split(',') if t}
		for tag in column_tags:
			if tag.lower() in tags:
				return tags[tag.lower()]
		return None


def parse_columns(string):
	'''Parse the columns preference

	Expects a string like C{"Backlog:todo, Doing:doing, Done:done"} and
	returns a list of C{(name, tag)} tuples. Parts without C{":"} use the
	name itself as tag.
	'''
	columns = []
	for part in (string or '').split(','):
		part = part.strip()
		if not part:
			continue
		if ':' in part:
			name, tag = part.split(':', 1)
			name = name.strip()
			tag = tag.strip().lstrip('@').strip()
		else:
			name = tag = part.lstrip('@').strip()
		if name and tag:
			columns.append((name, tag))
	return columns
