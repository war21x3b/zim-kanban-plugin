
# Copyright 2026

'''Editing of task tags and checkbox state in notebook pages.

This module implements the "move card" operation: given a checkbox task
on a page, replace the tag(s) that map to kanban columns and optionally
mark the checkbox as done or open. Only the parse tokens of the matching
list item are touched, the rest of the page content is left alone.
'''

import logging

from zim.notebook import Path
from zim.formats import ParseTree, UNCHECKED_BOX, CHECKED_BOX, BULLETLIST, NUMBEREDLIST, LISTITEM, TAG
try:
	from zim.parse.tokenlist import TEXT, END, tokens_to_text
except ImportError:
	# zim < 0.77
	from zim.tokenparser import TEXT, END, tokens_to_text

logger = logging.getLogger('zim.plugins.zim_kanban')


def _iter_checkbox_items(tokens):
	'''Iterate over (start, end, checked) for all checkbox list items

	For each checkbox item the region tokens[start:end] covers the item
	opener token plus its "own line" tokens, sub-lists are excluded.
	'''
	i = 0
	n = len(tokens)
	while i < n:
		t = tokens[i]
		if t[0] == LISTITEM and t[1].get('bullet') in (UNCHECKED_BOX, CHECKED_BOX):
			checked = t[1].get('bullet') == CHECKED_BOX
			j = i + 1
			while j < n \
			and tokens[j][0] not in (BULLETLIST, NUMBEREDLIST) \
			and tokens[j] != (END, LISTITEM):
				j += 1
			yield i, j, checked
			i = j
		else:
			i += 1


def _iter_open_checkbox_items(tokens):
	'''Iterate over (start, end) index pairs of open checkbox list items'''
	for start, end, checked in _iter_checkbox_items(tokens):
		if not checked:
			yield start, end


def _replace_column_tags(region, old_tag, new_tag, column_tags):
	'''Replace column tags in the token region of one list item

	Removes all tags that map to a kanban column. If C{old_tag} was found
	it is replaced in place by C{new_tag}, else C{new_tag} is appended to
	the end of the line. If C{new_tag} is C{None} the tags are just removed.

	@param region: list of tokens for the item line (without the LISTITEM opener)
	@returns: the new list of tokens, or C{None} if nothing changed
	'''
	column_tags_lower = {t.lower() for t in column_tags}
	old_tag_lower = old_tag.lower() if old_tag else None

	def _strip_preceding_space(new_region):
		if new_region and new_region[-1][0] == TEXT:
			if new_region[-1][1].isspace() and '\n' not in new_region[-1][1]:
				new_region.pop()
			elif new_region[-1][1].endswith(' '):
				new_region[-1] = (TEXT, new_region[-1][1][:-1])

	new_region = []
	i = 0
	insert_pos = None
	while i < len(region):
		t = region[i]
		if t[0] == TAG and t[1] and t[1].get('name', '').lower() in column_tags_lower:
			nxt = region[i + 1] if i + 1 < len(region) else None
			has_text = nxt is not None and nxt[0] == TEXT
			if insert_pos is None:
				# keep position of first removed column tag for in place replacement
				insert_pos = len(new_region)
				if new_tag is None:
					# pure removal: drop the whitespace that preceded the tag
					_strip_preceding_space(new_region)
			else:
				# additional column tag: drop the whitespace before it
				_strip_preceding_space(new_region)
			i += 2 if has_text else 1
			if i < len(region) and region[i] == (END, TAG):
				i += 1
			continue
		new_region.append(t)
		i += 1

	if new_tag is None:
		return new_region if insert_pos is not None or column_tags_lower else None

	triplet = [(TAG, {'name': new_tag}), (TEXT, ' @' + new_tag), (END, TAG)]
	if insert_pos is not None:
		# replace old tag in place, without the leading space
		triplet[1] = (TEXT, '@' + new_tag)
		new_region[insert_pos:insert_pos] = triplet
		return new_region

	# append new tag at end of the line, before a trailing newline
	if new_region and new_region[-1][0] == TEXT and new_region[-1][1].endswith('\n'):
		last = new_region[-1]
		new_region[-1] = (TEXT, last[1][:-1])
		new_region.extend(triplet)
		new_region.append((TEXT, '\n'))
	else:
		new_region.extend(triplet)
	return new_region


def move_task_to_column(notebook, pagename, description, source_tags, old_tag,
						new_tag, new_state, column_tags):
	'''Move a task to another kanban column

	Finds the checkbox item on page C{pagename} whose text matches
	C{description} and whose column tags match the source state. The
	column tag C{old_tag} is replaced by C{new_tag} (C{None} means the
	"Inbox" column, i.e. drop the old tag). If C{new_state} is C{True} the
	checkbox is marked done, if C{False} it is marked open, if C{None} the
	checkbox state is left unchanged.

	The page is stored back in the notebook.

	@param notebook: a L{Notebook} object
	@param pagename: name of the source page
	@param description: task description as indexed in the tasklist table
	@param source_tags: comma-separated tags from the tasklist indexer
	@param old_tag: current column tag or C{None}
	@param new_tag: new column tag or C{None}
	@param new_state: C{True}, C{False} or C{None}
	@param column_tags: list of all tags that map to columns
	@returns: C{True} if the page was changed and stored
	'''
	page = notebook.get_page(Path(pagename))
	if page is None:
		logger.warn('Kanban: page not found: %s', pagename)
		return False

	tree = page.get_parsetree()
	if tree is None:
		return False

	column_tags_lower = {t.lower() for t in column_tags}
	source_col_tags = {
		t.strip().lower() for t in (source_tags or '').split(',')
		if t.strip() and t.strip().lower() in column_tags_lower
	}

	tokens = list(tree.iter_tokens())
	for start, end, checked in _iter_checkbox_items(tokens):
		region = tokens[start + 1:end]
		text = tokens_to_text(region).strip()
		if text != description:
			continue

		candidate_col_tags = {
			t[1]['name'].lower() for t in region
			if t[0] == TAG and t[1] and t[1].get('name', '').lower() in column_tags_lower
		}
		if candidate_col_tags != source_col_tags:
			continue

		new_region = _replace_column_tags(region, old_tag, new_tag, column_tags)
		if new_region is None:
			new_region = region[:] # no tag change, but state may change

		if new_state is not None and checked != new_state:
			old_item = tokens[start]
			new_attribs = dict(old_item[1])
			new_attribs['bullet'] = CHECKED_BOX if new_state else UNCHECKED_BOX
			new_item = (old_item[0], new_attribs)
			tokens[start] = new_item

		if new_region is region and (new_state is None or checked == new_state):
			return False # nothing changed

		tokens[start + 1:end] = new_region
		new_tree = ParseTree.new_from_tokens(tokens)
		page.set_parsetree(new_tree)
		notebook.store_page(page)
		return True

	logger.warn('Kanban: could not find task "%s" on page %s', description, pagename)
	return False
