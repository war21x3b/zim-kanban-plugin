
# Copyright 2026

'''Kanban board plugin for zim.

Shows checkbox tasks from all pages in a kanban board in the side pane.
Open tasks are distributed over columns by tags, completed tasks are
shown in the special "Done" column. Dragging a card to another column
updates the tag and/or the checkbox state in the source page.
'''

import logging

from zim.plugins import PluginClass, find_extension
from zim.gui.notebookview import NotebookViewExtension
from zim.gui.widgets import RIGHT_PANE, PANE_POSITIONS
try:
	from zim.config.dicts import StringAllowEmpty
except ImportError:
	# zim < 0.77
	from zim.config import StringAllowEmpty
from zim.signals import DelayedCallback
from zim.notebook import NotebookExtension

from zim.plugins.tasklist import TaskListNotebookExtension
from zim.plugins.tasklist.indexer import TasksIndexer

from .gui import KanbanBoardWidget


logger = logging.getLogger('zim.plugins.zim_kanban')

DEFAULT_COLUMNS = 'Backlog:todo, Doing:doing, Done:done'
DEFAULT_INBOX_NAME = 'Inbox'
DEFAULT_DONE_TAG = 'done'

# Properties for our own TasksIndexer instance - same defaults as the
# tasklist plugin, so the table content matches what tasklist would build
KANBAN_INDEXER_PROPERTIES = {
	'labels': 'FIXME, TODO',
	'waiting_labels': 'Waiting, Planned',
	'nonactionable_tags': '@waiting, @planned',
	'all_checkboxes': True,
	'integrate_with_journal': 'none',
	'included_subtrees': '',
	'excluded_subtrees': '',
}


class KanbanPlugin(PluginClass):

	plugin_info = {
		'name': _('Kanban Board'), # T: plugin name
		'description': _('''\
This plugin adds a kanban board to the side pane. Checkbox tasks from
all pages are shown in columns that are defined by tags, e.g. a task
tagged "@doing" shows up in the "Doing" column. The "Done" column shows
completed tasks. Dragging a card to another column updates the tag and/or
the checkbox state in the source page.
'''), # T: plugin description
		'author': 'war21x3b',
		'help': 'Plugins:Kanban Board',
	}

	plugin_preferences = (
		# key, type, label, default
		('columns', 'string', _('Columns (format: "Name:tag, ...")'), DEFAULT_COLUMNS, StringAllowEmpty),
			# T: preferences option
		('inbox_name', 'string', _('Inbox column name'), DEFAULT_INBOX_NAME, StringAllowEmpty),
			# T: preferences option
		('show_inbox', 'bool', _('Show the Inbox column'), True),
			# T: preferences option
		('done_tag', 'string', _('Tag for completed tasks'), DEFAULT_DONE_TAG, StringAllowEmpty),
			# T: preferences option
		('pane', 'choice', _('Position in the window'), RIGHT_PANE, PANE_POSITIONS),
			# T: preferences option
	)


class KanbanNotebookExtension(NotebookExtension):

	__signals__ = {
		'tasklist-changed': (None, None, ()),
	}

	def __init__(self, plugin, notebook):
		NotebookExtension.__init__(self, plugin, notebook)
		self.indexer = None

		tasklist_ext = None
		try:
			tasklist_ext = find_extension(notebook, TaskListNotebookExtension)
		except ValueError:
			pass
		if tasklist_ext is not None:
			# tasklist plugin maintains the task table, just listen to it
			self.connectto(tasklist_ext, 'tasklist-changed')
		else:
			# set up our own indexer, like TaskListNotebookExtension does
			index = notebook.index
			if index.get_property(TasksIndexer.PLUGIN_NAME) != TasksIndexer.PLUGIN_DB_FORMAT:
				self._flag_reindex(index)
			self._setup_indexer(index, index.update_iter)
			self.connectto(index, 'new-update-iter', self._setup_indexer)

	@staticmethod
	def _flag_reindex(index):
		# Like index.flag_reindex(), but leaves folder rows alone: with
		# folders flagged as NEED_UPDATE the folder sweep in
		# FilesIndexer.update_folder() deletes flagged children from the
		# index instead of re-indexing them (zim 0.75 bug)
		from zim.notebook.index.files import STATUS_UPTODATE, STATUS_NEED_UPDATE, TYPE_FOLDER
		index.flag_reindex()
		index._db.execute(
			'UPDATE files SET index_status = ?'
			' WHERE node_type = ? AND index_status = ?',
			(STATUS_UPTODATE, TYPE_FOLDER, STATUS_NEED_UPDATE)
		)

	def _setup_indexer(self, index, update_iter):
		if self.indexer is not None:
			self.disconnect_from(self.indexer)
			self.indexer.disconnect_all()

		self.indexer = TasksIndexer.new_from_index(index, KANBAN_INDEXER_PROPERTIES)
		update_iter.add_indexer(self.indexer)
		self.connectto(self.indexer, 'tasklist-changed')

	def on_tasklist_changed(self, o):
		self.emit('tasklist-changed')

	def teardown(self):
		if self.indexer is not None:
			self.indexer.disconnect_all()
			self.notebook.index.update_iter.remove_indexer(self.indexer)
			self.indexer = None
		# the tasklist table is deliberately left in place - it is shared
		# with the tasklist plugin and can be re-used on next load


class KanbanNotebookViewExtension(NotebookViewExtension):

	def __init__(self, plugin, pageview):
		NotebookViewExtension.__init__(self, plugin, pageview)
		self._widget = None
		self.on_preferences_changed(plugin.preferences)
		self.connectto(plugin.preferences, 'changed', self.on_preferences_changed)

	def on_preferences_changed(self, preferences):
		if self._widget is None:
			self._widget = KanbanBoardWidget(
				self.pageview.notebook, self.navigation, self.uistate
			)
			self.add_sidepane_widget(self._widget, 'pane')

			nb_ext = find_extension(self.pageview.notebook, KanbanNotebookExtension)
			callback = DelayedCallback(10, self._widget.refresh)
			self.connectto(nb_ext, 'tasklist-changed', callback)

		self._widget.set_columns(
			preferences['columns'],
			preferences['inbox_name'],
			preferences['show_inbox'],
			preferences['done_tag'],
		)
