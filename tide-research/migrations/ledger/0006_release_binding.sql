-- C-17 internal, immutable authorization and request identity for post-crash checks.
ALTER TABLE releases ADD COLUMN authorization_binding TEXT;
