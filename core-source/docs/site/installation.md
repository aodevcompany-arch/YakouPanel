# YakouPanel Installation

## Supported platforms

- **Debian 13 (Trixie)** — primary supported platform.
- **Ubuntu 24.04 (Noble)** — supported.
- Other distributions and older Debian/Ubuntu releases are not supported.

## Requirements

| Resource | Minimum | Recommended |
|---|---:|---:|
| RAM | 2 GB | 4 GB+ |
| Disk | 20 GB | 40 GB+ SSD |
| CPU | 1 vCPU | 2 vCPU+ |
| Network | Public IPv4; inbound ports 22, 25, 53, 80, 443, 8443, 465, 587, 993 and 995 | Outbound 53/udp and 53/tcp |
| OS | Fresh Debian 13 or Ubuntu 24.04 | — |

The installer checks the OS, root access, systemd, CPU, memory and available disk before making system changes. On small VPS plans it provisions swap and limits build parallelism to reduce out-of-memory failures.

For mail delivery, configure the server's reverse-DNS/PTR record to match its hostname and confirm that the provider permits outbound TCP/25. DNS, MX, SPF, DKIM, DMARC and TLS records must match the domains you host.

## YakouPanel 2.1.0 RC3 — fresh VPS installation

The current 2.1.0 package is a **pre-release candidate**, not a production-certified stable release. The release workflow publishes an immutable pre-release for the exact source commit. Find its asset tag on the [YakouPanel GitHub Releases page](https://github.com/aodevcompany-arch/YakouPanel/releases). The tag has the form `release-abcdef123`.

The bootstrap downloads the prebuilt Linux binaries and installer, verifies the SHA-256 sidecar, and checks that the embedded manifest matches the selected release tag.

### Full installation

Replace `release-abcdef123` with the exact `release-<short-sha>` tag shown on the Releases page:

```bash
curl -fsSL "https://cdn.jsdelivr.net/gh/aodevcompany-arch/YakouPanel@v2.1.0-rc3/bootstrap.sh" \
  | sudo env \
      YAKOUPANEL_RELEASE_TAG=release-abcdef123 \
      YAKOUPANEL_MODULES=dns,mail,security,docker,docker_apps,python_apps,postgres,quota,api \
      bash
```

This selects every optional module: DNS, mail, security, Docker, user Docker apps, Python apps, PostgreSQL, quotas and the REST API. The installer still asks for the server hostname and first administrator details unless you supply the corresponding environment variables.

The pinned RC bootstrap automatically selects the development release channel. Do not treat this as a stable-channel install.

### Interactive module selection

To open the installer interface and choose Minimal, Web host, Mail server, Full or Custom, omit `YAKOUPANEL_MODULES`:

```bash
curl -fsSL "https://cdn.jsdelivr.net/gh/aodevcompany-arch/YakouPanel@v2.1.0-rc3/bootstrap.sh" \
  | sudo env YAKOUPANEL_RELEASE_TAG=release-abcdef123 bash
```

### Direct source installation

For a source build on the VPS instead of the prebuilt release bundle:

```bash
curl -fsSL "https://cdn.jsdelivr.net/gh/aodevcompany-arch/YakouPanel@v2.1.0-rc3/install.sh" \
  | sudo env YAKOUPANEL_RELEASE_CHANNEL=development \
      YAKOUPANEL_REPO_BRANCH=yakoupanel-core-source \
      YAKOUPANEL_MODULES=dns,mail,security,docker,docker_apps,python_apps,postgres,quota,api \
      bash
```

The source installer builds the frontend and backend on the VPS. The prebuilt bootstrap is preferred for a new server, especially on smaller VPS plans.

## Configuration variables

| Variable | Effect |
|---|---|
| `YAKOUPANEL_RELEASE_TAG=release-<short-sha>` | Install one exact pre-release bundle. The bootstrap selects the development channel for a pinned RC. |
| `YAKOUPANEL_RELEASE_CHANNEL=development` | Install the development source/release channel. |
| `YAKOUPANEL_MODULES=<comma-list>` | Select modules. The Full list is `dns,mail,security,docker,docker_apps,python_apps,postgres,quota,api`. |
| `YAKOUPANEL_HOSTNAME=<fqdn>` | Set the server FQDN and skip the hostname prompt. |
| `YAKOUPANEL_PUBLIC_IPV4=<ip>` | Override the detected public IPv4 address. |
| `YAKOUPANEL_PUBLIC_IPV6=<ip>` | Override the detected public IPv6 address. |
| `YAKOUPANEL_ADMIN_EMAIL=<email>` | Set the first administrator's email. |
| `YAKOUPANEL_ADMIN_USERNAME=<name>` | Set the first administrator's login name. |
| `YAKOUPANEL_DNS_FORWARDER=<ip>` | Use a reachable resolver when outbound UDP/53 is blocked. |

If `YAKOUPANEL_MODULES` is omitted from a direct source install, the installer defaults to the Web host profile (`dns,security,quota`). If it is set but empty, only the core platform is installed.

## Module overview

| Module | Function |
|---|---|
| `dns` | PowerDNS authoritative DNS and per-domain records. |
| `mail` | Stalwart mail server and Bulwark webmail; requires DNS. |
| `security` | CrowdSec, malware scanning, UFW firewall and AppArmor. |
| `docker` | Docker engine and administrator-managed applications. |
| `docker_apps` | Docker application hosting for users; requires Docker and does not work in an unprivileged container. |
| `python_apps` | Per-user Python application runtime. |
| `postgres` | PostgreSQL alongside MariaDB. |
| `quota` | Per-user disk quotas. |
| `api` | REST API and API keys. |

## After installation

```bash
yakoupanel version
yakoupanel repair --diagnose
systemctl --no-pager --full status yakoupanel-panel.service yakoupanel-agent.service
```

Update the installed panel with:

```bash
yakoupanel update
```

The RC installation follows the development channel until a stable release is formally promoted.

## Host limitations

- Unprivileged LXC containers are not supported.
- Docker/nspawn are not supported as the panel host.
- Privileged LXD may work on a recent host.
- A VPS provider may block SMTP or DNS traffic; verify these restrictions before enabling mail or authoritative DNS.
