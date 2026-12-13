# Tracking work: what the task templates still need from the engine

## What exists

The `todo`, `kanban` and `projects` templates and the `Status` and `Task` kinds. A person's AI keeps a to-do list or a
board; a team keeps spaces, sprints, subtasks, dependencies and comments, with `lead`, `member` and `viewer` roles.
Teammates join by invitation and become contacts, and their roles read through references into everything they may
`get` or `list` (columns, members, comments). Everything is private. The way to read it is in
`aisites/authoring.md` under "Tracking work".

The aim is to let a person or a team drop a tool like Jira or ClickUp. The templates cover the data. These are the
gaps, in the order they hurt.

## Gaps

### 1. No activity log

Private structures never enter the history, so "who moved this to Done, and when" exists only in the audit trail,
which keeps field names and not values. Teams expect a task's history.

**Build:** a private history per site, kept apart from the signed public one: the same rows, readable only by the
owner and by roles granted `history` on a structure. Decide how long it is kept and whether `redact` applies.

### 2. "Me" is a convention

A member record is keyed by the id the audit trail records (`owner`, or a contact's `ct_...`), by agreement. Nothing
stops the owner keying it otherwise.

**Build:** let a collection declare that its key is a contact id (as `owned` names a field), so `assignees=me`
works and the engine can say who "me" is.

### 3. Nobody is told

Assigning a task or a due date passing tells no one. This waits for webhooks and attention items
([notifications.md](notifications.md)): an item in `describe` for the owner, and an event a team's own tools can
act on.

### 4. Smaller

- **Saved questions.** `ask` answers as a visitor, so questions over private collections are of no use to the owner
  through MCP. The task filters live in each `tasks` description instead.
- **Choices of fixed values.** `priority` and `category` are checked by the kinds. A general `enum` field type would
  let owners make their own.
- **Recurring tasks, time tracking, burndown.** Each can be built from records and `schedule`, but none is offered.
- **Import.** A one-off converter from Jira or ClickUp exports into `add` operations would make switching cheap.

## Not planned

A board for people to look at. The engine serves no pages ([frontend.md](frontend.md)); the AI shows the board.
A host may build a read-only board page the way the analytics page is built, outside the engine.

## Order

1 first: it decides whether a team can live in it. Then 2, then 3 when webhooks land.
