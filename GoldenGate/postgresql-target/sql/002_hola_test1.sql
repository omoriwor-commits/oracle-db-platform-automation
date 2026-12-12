-- Target table for PRODBHR.HOLA.TEST1.
-- Run as the postgres superuser, connected to the ggtarget database:
--   psql -v ON_ERROR_STOP=1 -d ggtarget -f 002_hola_test1.sql
-- Before the first real run, match every column type and length to
-- `DESC hola.test1` on the Oracle source. Common mappings:
--   NUMBER(p)   -> numeric(p) or integer
--   VARCHAR2(n) -> varchar(n)
--   DATE        -> timestamp(0)
-- Replicat needs a primary key (or a usable unique key) to apply updates
-- and deletes correctly.

-- Matched to the source on 2026-12-12 (DESC HOLA.TEST1 in PRODBHR):
--   ID   NUMBER NOT NULL  -> numeric (no precision, like the Oracle column)
--   NAME VARCHAR2(50)     -> varchar(50)
CREATE TABLE IF NOT EXISTS hola.test1 (
    id   numeric PRIMARY KEY,
    name varchar(50)
);

ALTER TABLE hola.test1 OWNER TO ggadmin;
