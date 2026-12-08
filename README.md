# Rasid (راصد)

Rasid is an investigation tool for public information. Give it a username, an
email address, a domain or a photograph, and it gathers what public sources
say about it and writes one report.

The interface is Arabic by default, with an English switch. It opens a window
on Windows and macOS, and a terminal interface on Linux, Termux and any
machine without a display. Both interfaces do the same work and write the same
files.

Standard library only. No packages to install, no build step, no service to
sign up to.

![Window](docs/gui.png)

The terminal interface:

![Terminal](docs/terminal.png)

A generated report, four modules in one run:

![Report](docs/report.png)

## What it does

| Module | Input | Output |
| --- | --- | --- |
| Username | a handle | accounts across 70 sites, grouped by category, with display name, bio, avatar, follower counts and a private or suspended flag |
| Email | an address | mail records, Gravatar profile, optional breach lookup |
| Domain | a domain | registration data, DNS records, TLS certificate, HTTP answer |
| Image | a file or URL | camera, timestamp, GPS coordinates, place name, reverse image search links |

All four can run in one command and land in a single report with one summary
at the top.

### Username search

The site list lives in `data/sites.json`, so it can be updated without
touching code. Each entry says how to recognise a missing profile: a status
code, or a marker string for sites that answer 200 for everything.

Sites that refuse automated connections are marked in the database and are
reported as blocked, never as missing, so a refusal is never counted as a
wrong answer.

### Variants

`--variants` also tries the handle with leet substitutions, added digits,
dots and underscores, and common prefixes and suffixes. Each result records
which rule produced the candidate.

### Concurrency and limits

Requests run in a thread pool (12 by default) with a per host delay of 0.7
seconds, a timeout, and a limited number of retries on 429 and 5xx answers.
One site that fails never stops the run.

### Reports

Every run writes three files into `reports/`:

- a self contained HTML report, dark with green accents, in the run language
- a JSON file with every field collected
- a CSV file with one row per account

### History

Runs are remembered per target in `~/.rasid/history`, so the next run can say
what appeared, changed or disappeared since the last one.

## Install

Rasid needs Python 3.8 or newer. Nothing else.

### Windows

1. Install Python from python.org and tick "Add Python to PATH".
2. Download the repository (Code, then Download ZIP) and unpack it.
3. Double click `rasid.py`, or run `python rasid.py` in the folder.

Tkinter ships with the Windows installer, so the window opens directly. If
you prefer the terminal, run `python rasid.py --cli`.

### Termux (Android)

```
pkg update
pkg install python
git clone https://github.com/kheetdev/rasid
cd rasid
python rasid.py
```

There is no display in Termux, so Rasid opens the terminal interface by
itself. Arabic renders correctly in Termux's terminal.

### Linux and macOS

```
git clone https://github.com/kheetdev/rasid
cd rasid
python3 rasid.py
```

The window is used when a display is present; otherwise the terminal
interface starts. `--cli` and `--gui` force either one.

## Usage

```
python rasid.py                                     open the interface
python rasid.py --cli                               force the terminal interface
python rasid.py -u noor                             search one handle
python rasid.py -u noor --variants                  search the handle and its variants
python rasid.py -u noor -e you@example.com -d example.com -i photo.jpg
                                                    four modules, one report
python rasid.py -i https://example.com/photo.jpg    analyse an image by URL
python rasid.py --categories developer,social -u noor
python rasid.py --only GitHub,Telegram -u noor
python rasid.py --list-sites                        print the site database
python rasid.py --update-sites                      refresh the database
python rasid.py --lang en --cli -u noor             English interface
```

Useful options: `-t/--threads`, `--timeout`, `--retries`, `--host-delay`,
`--proxy`, `--user-agent`, `--hibp-key`, `--no-history`, `--no-geocode`,
`-o/--out`, `--open`.

### Breach check

The email module asks Have I Been Pwned only when you supply your own key:

```
export RASID_HIBP_KEY=your-key          (setx RASID_HIBP_KEY your-key on Windows)
python rasid.py -e you@example.com
```

Without a key the module says so plainly and the rest of the run continues.

### Image module

Rasid reads EXIF from JPEG and, where the file carries it, HEIC. It reports
camera make and model, the capture time and GPS coordinates when present,
turns the coordinates into a place name through OpenStreetMap Nominatim (one
request per run) and prepares reverse image search links for Google Lens,
Yandex, Bing and TinEye. For a local file the links point at the services and
the output says the file has to be uploaded by hand; Rasid does not upload
anything.

What it does not do: it does not detect faces, does not compare them and does
not try to name anyone in a photograph. Face matching is unreliable and turns
a research tool into a surveillance tool, so it is not part of this project.

## The site database

`data/sites.json` is plain JSON:

```json
{
  "name": "GitHub",
  "category": "developer",
  "url": "https://github.com/{username}",
  "check": "status"
}
```

`check` is `status` (a 2xx answer means the profile exists) or `text`, which
uses `not_found_body` or `expect_body` for sites that answer 200 either way.
An entry may also carry `profile` (a different page for the human link),
`waf` (the site often refuses automated connections) and `note`.

`--update-sites` fetches a newer copy from the repository, validates it, keeps
a `.bak` of the previous file and refuses anything that fails validation.

## Tests

```
python -m unittest discover -s tests -v
```

61 tests, no network access required.

## Responsible use

Rasid reads public pages with ordinary HTTP requests. It does not log in, does
not bypass a block, a paywall or a rate limit, does not touch private data and
does not store credentials. It has no feature that attacks an account, guesses
a password or scrapes private content, and it never will.

Use it on your own accounts, or on accounts you have explicit permission to
check. A profile that is private stays private: Rasid reports the flag and
moves on.

Some sites dislike automated requests. Keep the default delays, do not raise
the worker count for a single host, and stop if a site asks you to.

## Licence

PolyForm Strict License 1.0.0. You may use Rasid for noncommercial purposes.
You may not distribute it, and you may not use it to build or run a competing
product. See `LICENSE` for the full text.

Copyright (c) 2026 kheetdev. All rights reserved.
