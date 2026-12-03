# Security

## Deployment model

English Listening 2.1 runs on a trusted household network. The standalone web UI uses a local household account. First setup requires a private code from the server's data directory. Signed-in family members share plans, output devices, playlists and learning progress.

The default Compose file publishes port 19098 on all host interfaces. Limit access to your trusted network. For remote access, use your secured network access path and configure TLS when exposing a web origin. Set `public_url` to the exact browser origin used for login and requests.

The optional legacy Home Assistant integration uses HA authentication and an MQTT broker. Restrict broker credentials and permissions because MQTT can issue playback commands.

On a new installation, the first person to complete the account form creates the household account. Complete setup on a trusted network before sharing the address.

The MA token, password reset codes, account sessions, optional MQTT credentials, private configuration, SQLite
database and operational backups require restricted access. The SQLite database
can contain authentication/session records as well as plan state. A backup of it
must be treated as private even if only learning progress was being investigated.

## Reporting a vulnerability

Use **Security → Report a vulnerability** on the repository when private reporting
is enabled. If that option is unavailable, open an issue requesting a private
reporting channel without including vulnerability details.
Do not post credentials, private recordings, raw session data or an exploitable
authentication bypass in a public issue.

Include the affected version/revision, deployment mode, a minimal reproduction and
the impact. Use synthetic users and IDs. If a credential was exposed, revoke it
through its owning service; deleting a public comment or rewriting a Git commit
does not revoke the credential.

Reports should target the latest source or a supported release. This project has
no published response-time SLA. Compatibility and acceptance evidence are listed
in [validation](validation/README.md); an HTTP health response alone is not proof
that every downstream service or output device is working.
