BRD-210: Archive a board

As a board owner I can archive a board from the boards list so it no longer clutters my list.

Acceptance criteria
1. Each board row in the boards list has an "Archive" action.
2. Archiving calls `POST /api/v1/boards/{id}/archive`; on success the board disappears from the list.
3. If archiving fails, show the alert "Couldn't archive the board. Try again." and keep the board in the list.
4. Archived boards (`archived: true`) are not shown in the boards list.
