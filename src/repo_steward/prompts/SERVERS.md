
## Servers

An alert about a server itself (a full disk, a stuck container, a failing service) is fixed on the server, not in
code. The ops tools reach the servers through a gate of fixed commands: diagnose with the read-only ones first,
and repair with a prune or a justified restart. The ops skill says which
tool fits which alert.
