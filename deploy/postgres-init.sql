-- One database and one role per service: no service can read another's data.
CREATE ROLE node LOGIN PASSWORD 'local-only';      CREATE DATABASE node OWNER node;
CREATE ROLE signing LOGIN PASSWORD 'local-only';   CREATE DATABASE signing OWNER signing;
CREATE ROLE manager LOGIN PASSWORD 'local-only';   CREATE DATABASE manager OWNER manager;
CREATE ROLE second LOGIN PASSWORD 'local-only';    CREATE DATABASE second OWNER second;
