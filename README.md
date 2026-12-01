# Kanban Board plugin for Zim

A third-party plugin for [Zim Desktop Wiki](https://zim-wiki.org/) that shows
checkbox tasks from all pages as a kanban board in the side pane.

![Kanban board in the side pane](screenshot.png)

## Features

- **Tag-based columns**: tasks are distributed over columns by tags, e.g.
  `@todo`, `@doing`, `@done`.
- **Done column**: completed checkbox tasks (`[*]`) are shown in the special
  "Done" column.
- **Drag and drop**: move cards between columns to change their tag and/or
  checkbox state.
- **Project colors**: start a task with a marker like `[Project] task text` to
  give all tasks of that project the same background color.
- **Works with or without the built-in Task List plugin**.

## Requirements

- Zim 0.70 or newer (tested on 0.75.1 and 0.77.2)
- Python 3
- GTK 3 / PyGObject (already required by Zim)

## Installation

1. Clone or download this repository.
2. Copy or symlink the plugin folder into Zim's user plugin directory:

   ```bash
   mkdir -p ~/.local/share/zim/plugins
   ln -s /path/to/zim-kanban-plugin ~/.local/share/zim/plugins/zim_kanban
   ```

   The folder name inside `~/.local/share/zim/plugins/` **must** be
   `zim_kanban` (with an underscore, not a hyphen).

3. Restart Zim.
4. Enable the plugin: **Edit → Preferences → Plugins → Kanban Board**.

## Troubleshooting

If the plugin does not show up in the Preferences dialog or cannot be enabled:

1. **Check the folder name**. The plugin folder must be named `zim_kanban`
   inside `~/.local/share/zim/plugins/`. If you downloaded the repository as
   a ZIP file, GitHub may have named the folder `zim-kanban-plugin` — rename
   it to `zim_kanban` or use a symlink as shown above.

2. **Check the folder contents**. The folder must contain `__init__.py`,
   `gui.py`, and `editing.py`.

3. **Run Zim in debug mode** to see the exact error:

   ```bash
   zim -D
   ```

   Then open **Edit → Preferences → Plugins** and try to enable the plugin.
   Any import or loading error will be printed to the terminal.

4. **Test the import manually**:

   ```bash
   python3 -c "from zim.plugins import PluginManager; PluginManager.load_plugin('zim_kanban'); print('OK')"
   ```

   If this prints an error, the traceback will show exactly what went wrong.

5. **Tasks with no source page are skipped**. If the log shows a warning like
   `Kanban: skipped N task(s) with no source page`, the task index contains
   stale entries that no longer point to an existing page. The board simply
   ignores them; running a full reindex of the notebook
   (**Tools → Re-index notebook**, or `zim --index`) clears them.

None of these steps modify your notebook content. The plugin only reads the
task index and rewrites a single list item when you drag a card.

## Usage

Write tasks on any page using Zim checkbox syntax:

```text
[ ] Write report @todo
[ ] Fix login bug @doing
[ ] Buy milk
[*] Already done task @done
```

The board appears in the side pane and shows the tasks in columns:

| Tag | Default column |
|-----|----------------|
| (none) | Inbox |
| `@todo` | Backlog |
| `@doing` | Doing |
| checkbox checked | Done |

Columns can be configured in the plugin preferences: you can rename them,
add new ones or remove existing ones. The **Inbox** column (tasks without a
column tag) can be renamed or hidden as well.

### Project markers

Use a prefix in square brackets to color tasks by project:

```text
[ ] [Alpha] Write report @todo
[ ] [Beta] Fix login bug @doing
[ ] [Alpha] Buy milk
```

All tasks with the same marker share one background color.

### Drag and drop

- Drop a card on **Done** to mark it completed.
- Drop a completed card on another column to reopen it and set that column's
  tag.
- Drop a card on **Inbox** to remove its column tag.

## Configuration

Open **Edit → Preferences → Plugins → Kanban Board → Configure**.

- **Columns**: comma-separated list of `Name:tag` pairs, e.g.
  `Backlog:todo, Doing:doing, Done:done`. Rename columns here, add new
  `Name:tag` pairs, or remove entries to delete columns. The order in this
  list is the left-to-right order on the board. Parts without `:` use the
  name itself as tag.
- **Inbox column name**: display name of the column for tasks without a
  column tag (default `Inbox`).
- **Show the Inbox column**: uncheck to hide tasks that have no column tag.
- **Tag for completed tasks**: the tag that identifies the "Done" column
  (default `done`). Completed checkbox tasks are shown in the column with
  this tag; remove that column to hide completed tasks.
- **Position**: where the board appears in the window.

For example, to keep only three columns named "New", "In progress" and
"Finished" and use `@wip`/`@closed` tags:

```text
Columns:            In progress:wip, Finished:closed
Inbox column name:  New
Tag for completed:  closed
```

Any number of columns is supported, including none (only Inbox).

## License

This plugin is licensed under the GNU General Public License v2 or later,
matching Zim's license. See [LICENSE](LICENSE) for the full text.
