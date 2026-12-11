-- Creates the GoldenGate login role and the target database.
-- Run as the postgres superuser, connected to the postgres database:
--   psql -v ON_ERROR_STOP=1 -v ggadmin_password="$PG_GGADMIN_PASSWORD" -d postgres -f 000_role_and_database.sql
-- Safe to run more than once: each object is created only if it is missing.

SELECT format('CREATE ROLE ggadmin LOGIN PASSWORD %L', :'ggadmin_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ggadmin')
\gexec

SELECT 'CREATE DATABASE ggtarget'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'ggtarget')
\gexec

GRANT CONNECT ON DATABASE ggtarget TO ggadmin;
