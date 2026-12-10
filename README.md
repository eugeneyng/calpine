## calpine
[Version 0.0.1](https://semver.org/)

[![Contributors][contributors-shield]][contributors-url]
[![Forks][forks-shield]][forks-url]
[![Stargazers][stars-shield]][stars-url]
[![Issues][issues-shield]][issues-url]
[![project_license][license-shield]][license-url]
[![GHCR][ghcr-shield]][ghcr-url]
[![Docker Hub][dockerhub-shield]][dockerhub-url]

## Table of contents

- [Introduction](#introduction)
  - [Features](#features)
- [Configuration](#configuration)
- [Contribute](#contribute)
  - [Contribute as a community](#contribute-as-a-community)
  - [Contribute as a developer](#contribute-as-a-developer)
  - [Donate](#donate)
- [Contact](#contact)
- [License](#license)

## Introduction

calpine is an open source front end for CalDAV. It's intended to interface with [Radicale](https://radicale.org) and [Baikal](https://sabre.io/baikal/). It was made because I didn't find there to be any good front-ends to the CalDAV servers.

### Features

## Configuration

calpine is configured through a single `config.yml` file, not environment
variables. It is created on first run and can be edited either directly on disk
or from the built-in settings page at `/settings`.

```yaml
timezone: UTC
caldav:
  url: http://localhost:5232/
  username: admin
  password: admin
debug: false
```

Saving from the settings page validates the YAML and applies the new values to
the running app without a restart. `debug` is the exception: it only takes
effect the next time calpine starts. `config.example.yml` is a starting point.

The settings page has no login and displays the CalDAV password, so only expose
calpine on a trusted network.

### Docker

Published images are available on both registries:

```sh
docker pull ghcr.io/eugeneyng/calpine:latest
# or
docker pull squeegene/calpine:latest
```

In Docker the config lives at `/data/config.yml` inside the container, backed by
`./data/config.yml` on the host. It survives container rebuilds and restarts,
and Docker creates `./data` and seeds the file on first run:

```sh
docker compose up -d
docker compose exec calpine cat /data/config.yml
```

To edit it directly instead of using the web page, edit the file on the host:

```sh
vi ./data/config.yml
```

To build the image locally instead of pulling, add `build: .` to the service in
`compose.yaml` and run `docker compose up -d --build`.

Pushing a tag like `v1.2.3` builds and publishes `1.2.3`, `1.2` and `latest`
tags for both `linux/amd64` and `linux/arm64`.

Existing `TZ`, `CALDAV_URL`, `CALDAV_USERNAME`, `CALDAV_PASSWORD` and
`FLASK_DEBUG` environment variables are still used to seed the defaults the
first time the file is generated. After that, `config.yml` is authoritative.

## Contribute

Do you want to lend a hand? That’s great! We accept contributions from everyone, regardless of form.

Here are some of the things you can do to help.

### Contribute as a community

- Unlike Fight Club, the best way to help is **to actually talk about calpine** as much as you can in blog posts and articles, or on social media.
- You can answer questions in [the issue tracker](https://github.com/eugeneyng/calpine/issues) to help other community members.
- You can financially support calpine’s development [on Ko-Fi](https://ko-fi.com/eugeneng) or by subscribing to [a paid account]() (coming soon).

### Contribute as a developer

- Read our [Contribution Guide]() (coming soon).
- Install [the developer version locally]() (coming soon) so you can start contributing.
- Look for [issues labelled ‘Bugs’]() (coming soon) if you are looking to have an immediate impact on calpine.
- Look for [issues labelled ‘Help Wanted’]() (coming soon). These are issues that you can solve relatively easily.
- Look for [issues labelled ’Good First Issue’]() (coming soon). These issues are for people who want to contribute, but try to work on a small feature first.
- If you are an advanced developer, you can try to tackle [issues labelled ‘Feature Requests’]() (coming soon). These are harder to do and will require a lot of back-and-forth with the repository administrator to make sure we are going to the right direction with the product.

### Donate

You can support the development of calpine [on Ko-Fi](https://ko-fi.com/eugeneng). Thanks for your help.

## Contact

- [Eugene](https://github.com/eugeneyng)

<!-- MARKDOWN LINKS & IMAGES -->
<!-- https://www.markdownguide.org/basic-syntax/#reference-style-links -->
[contributors-shield]: https://img.shields.io/github/contributors/eugeneyng/calpine.svg
[contributors-url]: https://github.com/eugeneyng/calpine/graphs/contributors
[forks-shield]: https://img.shields.io/github/forks/eugeneyng/calpine.svg
[forks-url]: https://github.com/eugeneyng/calpine/network/members
[stars-shield]: https://img.shields.io/github/stars/eugeneyng/calpine.svg
[stars-url]: https://github.com/eugeneyng/calpine/stargazers
[issues-shield]: https://img.shields.io/github/issues/eugeneyng/calpine.svg
[issues-url]: https://github.com/eugeneyng/calpine/issues
[license-shield]: https://img.shields.io/github/license/eugeneyng/calpine.svg
[license-url]: https://github.com/eugeneyng/calpine/blob/master/LICENSE
[ghcr-shield]: https://img.shields.io/badge/ghcr.io-eugeneyng%2Fcalpine-2496ED?logo=github&logoColor=fff
[ghcr-url]: https://github.com/eugeneyng/calpine/pkgs/container/calpine
[dockerhub-shield]: https://img.shields.io/docker/v/squeegene/calpine?logo=docker&logoColor=fff&label=dockerhub
[dockerhub-url]: https://hub.docker.com/r/squeegene/calpine
<!-- Shields.io badges. You can a comprehensive list with many more badges at: https://github.com/inttter/md-badges -->
[Alpine.js]: https://img.shields.io/badge/Alpine.js-8BC0D0?logo=alpinedotjs&logoColor=fff
[Alpine-url]: https://alpinejs.dev/
[Docker]: https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=fff
[Docker-url]: https://docker.com/
[Git-url]: https://git-scm.com/
