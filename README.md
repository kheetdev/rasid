# Rasid

Rasid finds a username across social networks, and reads what a photo says about itself.

It is a modified version of [Sherlock](https://github.com/sherlock-project/sherlock), which is MIT
licensed. The site list, the checks and the look of the terminal output are Sherlock's work. This
version adds Arabic output and a photo metadata module, and removes the advert and the update
check. Every change is listed in [NOTICE](NOTICE).

## Install

Python 3.9 or newer.

```sh
python3 -m pip install .
```

The username scan needs three packages, which the line above installs for you: `requests`,
`requests-futures` and `colorama`. On Termux:

```sh
pkg install python
python3 -m pip install -r requirements.txt
```

The photo module needs one more package, and nothing else does:

```sh
python3 -m pip install ".[image]"
```

## Use

```sh
rasid <username>                      # every site in the bundled list
rasid --site GitHub --site Reddit <username>
rasid <username> --print-all          # also list the sites where the name is free
rasid --ar <username>                 # Arabic output
```

From a checkout without installing, `python3 -m sherlock_project <username>` does the same.

### Several inputs

```sh
rasid alice bob --txt --output results/
```

Each input writes its own file in `results/`, and the run ends with one line per input:

```
[*] Combined report
    alice   12 results
    bob      9 results
```

With a single input, `--output` names the file itself. With several inputs it names a folder.

### Photo metadata

```sh
rasid --image photo.jpg
rasid --image https://example.com/photo.jpg
rasid --image photo.jpg <username>     # one run covers a photo and a username
```

It prints the camera, the capture time, the GPS position with a map link and a place name, and, for
a photo given as a link, reverse image search links. A local file has no public URL, so reverse
image search is only offered for a link.

The place name comes from OpenStreetMap's Nominatim service, which is the only network call this
module makes; `--no-geocode` skips it. Nothing here identifies people: there is no face recognition
and no name is attached to anyone in a photo.

## Output files

| Flag | Writes |
| --- | --- |
| `--txt` | one URL per found site, plus a total line |
| `--csv` | username, site, main URL, profile URL, status, HTTP status, response time |
| `--output PATH` | the file, or the folder when there are several inputs |
| `--folderoutput DIR` | a folder with one file per input |

The status column holds `Claimed`, `Available`, `Unknown`, `Illegal` or `WAF`, or the Arabic
equivalent with `--ar`.

## Licence

MIT, see [LICENSE](LICENSE). This is a modified version of Sherlock; see [NOTICE](NOTICE) for the
base commit and the list of changes.
