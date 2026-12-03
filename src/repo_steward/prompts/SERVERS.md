
## Servers

An alert about a server itself (a full disk, a stuck container, a failing service) is fixed on the server, not in
code. The ops tools reach the servers through a gate of fixed commands: diagnose with the read-only ones first,
repair with a prune or a justified restart, and propose anything destructive to the owner. The ops skill says which
tool fits which alert.
