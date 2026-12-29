# YakouPanel 2.1.0 RC1 — Hosting Control Panel

YakouPanel is a server and web-hosting control panel for managing hosting accounts, websites, domains, DNS, mail, databases, applications, backups, security and reseller workflows.

**Release status:** fresh staging installs and new-VPS validation only. This candidate is not a production certification. Read [RELEASE-CANDIDATE-2.1.txt](./RELEASE-CANDIDATE-2.1.txt) before deployment.

## Included platform

- Web hosting with Nginx, PHP-FPM, MariaDB and Redis.
- Domain, DNS, SSL and nameserver management.
- Optional Stalwart mail and Bulwark webmail.
- Security controls, firewall, intrusion detection and malware scanning.
- Docker applications, Python application runtime and PostgreSQL.
- Backups, quotas, API access and reseller workflows.
- YakouGPS integration components; the complete tenant-side device-management journey still requires end-to-end acceptance.

## Reseller workflow

An administrator enables an existing non-admin hosting user and sets a maximum client count. Resellers request hosting; administrators provision accounts through the existing user-creation workflow and assign them. Resellers receive no delegated root access, arbitrary account access, billing authority or automatic provisioning.

## Installation

Use the prebuilt release bootstrap described in [Installation](./docs/site/installation.md). For the 2.1.0 RC1 build, install by its exact `release-<short-sha>` tag and keep the server on the development channel until the stable release is promoted.

## Licensing and notices

This distribution retains its applicable open-source license terms and required notices. See [LICENSE](./LICENSE) and [YakouPanel legal notice](./panel-ui/public/yakou-legal.html).
