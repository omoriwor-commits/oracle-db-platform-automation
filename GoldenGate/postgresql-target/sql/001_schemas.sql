-- Schemas for the replicated table and for the GoldenGate checkpoint table.
-- Run as the postgres superuser, connected to the ggtarget database:
--   psql -v ON_ERROR_STOP=1 -d ggtarget -f 001_schemas.sql
-- PostgreSQL 15 and later do not let ordinary users create objects in public,
-- so GoldenGate gets its own ggadmin schema for the checkpoint table.

CREATE SCHEMA IF NOT EXISTS hola AUTHORIZATION ggadmin;
CREATE SCHEMA IF NOT EXISTS ggadmin AUTHORIZATION ggadmin;
