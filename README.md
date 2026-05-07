# Schoology Course Downloader

Downloads all assignments, documents, and pages from your Schoology courses — then flattens any lone-file folders for a clean output structure.

Built for schools using Microsoft SSO (e.g. Harker).

## Requirements

- Python 3.8+
- `requests`
- `python-dotenv`

Install dependencies:

```bash
pip install requests python-dotenv
```

## Setup

### 1. Get your cookie string

1. Log into `schoology.harker.org` in Chrome or Firefox
2. Open DevTools (`F12`) → **Network** tab
3. Refresh the page and click any request to `schoology.harker.org`
4. Under **Request Headers**, copy the full value after `Cookie:`

### 2. Create a `.env` file

In the same folder as the script, create a `.env` file:

```
COOKIE_STRING=your_cookie_string_here
```

### 3. Configure the script (optional)

At the top of `schoology_downloader.py`:

| Variable           | Default                        | Description                                                 |
| ------------------ | ------------------------------ | ----------------------------------------------------------- |
| `SCHOOLOGY_DOMAIN` | `https://schoology.harker.org` | Your school's Schoology URL                                 |
| `OUTPUT_DIR`       | `./schoology_downloads`        | Where files are saved                                       |
| `COURSE_FILTER`    | `"AP Biology"`                 | Only download matching courses. Set to `""` for all courses |
| `REQUEST_DELAY`    | `0.3`                          | Seconds between requests (be kind to the server)            |

## Usage

```bash
python schoology_downloader.py
```

The script will:

1. Fetch all your enrolled course sections
2. Download documents, assignments, and pages (with attachments) into a nested folder structure mirroring Schoology's folders
3. Save links as `.url` shortcut files
4. Flatten any folders that contain only a single file

## Output structure

```
schoology_downloads/
└── AP Biology/
    ├── Unit 1 - Chemistry of Life/
    │   ├── Lecture Notes.pdf
    │   └── Lab Report Template.docx
    ├── Unit 2 - Cell Structure/
    │   └── ...
    └── Syllabus.pdf
```

## Troubleshooting

**Redirected to login / 401 Unauthorized**
Your cookies have expired. Log into Schoology again and repeat the cookie-copying steps.

**No sections found**
Make sure your `COOKIE_STRING` is set correctly in `.env` and that you're enrolled in at least one course.

**A file shows as an error**
Some attachments may be restricted or hosted on external services. The script will skip them and continue.
