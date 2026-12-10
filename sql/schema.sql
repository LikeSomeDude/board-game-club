CREATE TABLE games (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL CHECK (length(trim(title)) > 0)
);

CREATE TABLE copies (
    id INTEGER PRIMARY KEY,
    game_id INTEGER NOT NULL REFERENCES games(id),
    inventory_number TEXT NOT NULL UNIQUE CHECK (length(trim(inventory_number)) > 0),
    status TEXT NOT NULL DEFAULT 'usable' CHECK (status IN ('usable', 'maintenance'))
);

CREATE TABLE members (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0)
);

CREATE TABLE loans (
    id INTEGER PRIMARY KEY,
    copy_id INTEGER NOT NULL REFERENCES copies(id),
    member_id INTEGER NOT NULL REFERENCES members(id),
    issued_on TEXT NOT NULL CHECK (date(issued_on, '+0 days') IS issued_on),
    due_on TEXT NOT NULL CHECK (date(due_on, '+0 days') IS due_on AND due_on >= issued_on),
    returned_on TEXT CHECK (
        returned_on IS NULL OR (date(returned_on, '+0 days') IS returned_on AND returned_on >= issued_on)
    )
);

CREATE TABLE reservations (
    id INTEGER PRIMARY KEY,
    game_id INTEGER NOT NULL REFERENCES games(id),
    member_id INTEGER NOT NULL REFERENCES members(id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'fulfilled', 'cancelled'))
);

CREATE UNIQUE INDEX one_open_loan_per_copy ON loans(copy_id) WHERE returned_on IS NULL;
CREATE UNIQUE INDEX one_queued_reservation_per_member_and_game
    ON reservations(game_id, member_id) WHERE status = 'queued';
