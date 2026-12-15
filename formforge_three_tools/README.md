# FormForge Studio — one application, three tools

Fill real-world forms in bulk from spreadsheet or synthetic data, with output that can look scanned and
comes with exact answer data for testing OCR and document-AI systems.

## Tools
1. **Form Coordinate Picker:** upload a PNG/JPG/WEBP/PDF and press **Detect fields**, or draw rectangles yourself. Review, rename, retype and save the template.
2. **FormForge Template Manager:** browse saved templates, see their fields, reopen them for editing, delete them.
3. **Bulk Form Generator:** import CSV/XLS/XLSX or generate up to 10,000 synthetic records, map columns to fields with a live to-scale preview, preview a record with scan effects, then generate the batch in the background.

The three tools are separate screens in one Flask application and share template, data and image storage.

## Run
Works on Windows, macOS and Linux with Python 3.9 or newer.

```bash
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-ocr.txt   # optional: OCR labels for auto-detected fields
python app.py
```
Open http://127.0.0.1:5050. To use another port: `PORT=8080 python app.py` (Windows PowerShell: `$env:PORT=8080; python app.py`).

On Windows, if `python` opens the Microsoft Store, use `py` instead. On macOS, port 5000 is avoided on purpose: AirPlay Receiver uses it.

### Cross-platform notes
- **Fonts are bundled** in `fonts/` (DejaVu Sans/Serif/Mono in all styles, plus the handwriting fonts), so output is pixel-identical on every OS and never depends on installed fonts.
- Text files are read and written as UTF-8. CSV uploads also accept Excel's Windows encoding (cp1252).
- Image files are read in a way that works in folders with non-English names (e.g. `C:\Users\Vamsī\...`).
- OCR (`requirements-ocr.txt`) is a separate install because its onnxruntime dependency can lag behind the newest Python release. If it won't install, everything else still works: detection still finds fields, and digital PDFs still use their own text for labels.

## Features

### Auto-detect fields (Tool 1)
- **Fillable PDFs:** uses the PDF's own form fields: exact rectangles, names, checkboxes (with their "on" value), signature fields and character-box (comb) sizes.
- **Other forms:** OpenCV finds drawn boxes, underlines ("Name ______"), rows of equal small boxes (character-box fields, e.g. a 10-box PAN), lone small squares (checkboxes) and photo-shaped boxes. Fields that already contain ink are skipped.
- **Labels:** taken from the PDF text layer for digital PDFs, otherwise read by OCR. Labels are found to the left of a field, above it, or (for photo boxes) inside it. Checkbox labels become the value that ticks them ("☐ Female" ticks when the value is Female).
- Suggestions appear as dashed orange boxes: click one to accept it, or **Accept all**, then fix labels/types in the field list.

### Field types
- **Text** (name, DOB, address, phone, email, other): font, size, style, alignment, colour, exact/shrink/wrap fitting.
- **Character boxes:** set *Character boxes* to the number of boxes; each character is centred in its own box. Spaces take a box. Use *Use → Digits only* to turn "1234 5678 9012" into 12 digits.
- **Checkbox:** ticked when the mapped value matches *Tick when value is* (comma-separate several values; blank means yes/true/1/x). Mark: tick, cross or filled.
- **Signature:** if the value is an image file name from the library it is placed like a scan (white becomes transparent); otherwise the text is written in a slanted signature style, auto-sized to the box.
- **Photo:** cropped to fill the box; from a file-name column, else rotating through uploaded photos, else an illustrated placeholder.

### Values and test data
- **Synthetic data** adds `FIRST_NAME`, `LAST_NAME`, `FATHER_NAME`, `MARITAL_STATUS`, `PAN` (AAAAP + surname initial + 4 digits + letter) and `AADHAAR` (12 digits with a valid Verhoeff check digit). These are format-valid test values, not real people.
- **Value formatting** per field: derive (age from date, initials, first/last word, digits only), date format (DD/MM/YYYY, DDMMYYYY for boxes, DD MMM YYYY…), case, masking (keep last N characters: `XXXX XXXX 9012`), prefix/suffix (`+91 `).
- **Combine columns:** join two or three columns with a separator (e.g. ADDRESS + CITY).
- **Auto-map** matches field labels to column names (with common synonyms such as Mobile → PHONE), and matches checkboxes to the column whose values contain their option.

### Live preview at real size (Tool 3, Mapping)
- Font sizes are in the form image's **own pixels**, so a size looks the same relative to the form whatever its resolution.
- The preview is rendered by the same engine as the output, so what you see is what you get: fonts, handwriting, character boxes, checkboxes, signatures and photos.
- Each field card shows its box size, effective font and line height, the value, and whether it fits; boxes that don't fit are outlined red. **Fit to box** picks the largest size that fits. Pick any data row, or show field labels before data is loaded.

### Handwriting
Bundled fonts (identical on every OS): **Caveat** (handwriting), **Dancing Script** (script) and **Homemade Apple** (signature). The *Handwriting effect* option adds per-character baseline, size and spacing variation so no two records look machine-identical.

### Scan effects and answer files
- Presets: none, light scan, office scanner, phone photo/fax, with editable limits: rotation, blur, noise, JPEG compression, paper tint, blue/black pen ink. Each record gets its own random variation (reproducible).
- **Answer files:** for every record, JSON with the source row and, per page and field: the final value, raw value, field box, written-text box, per-character boxes for character-box fields, checkbox state, and the scan effects applied. When a page is rotated, boxes are rotated too (`polygon` plus an axis-aligned `box`). Also combined into `annotations.jsonl`.
- **Show answer boxes** in the preview draws them over the image so you can check alignment.

### Output and batch jobs
- **JPG images**, or **one PDF per record** (page size preserved for PDF-based forms).
- **Templates per record:** rotate through selected templates, or put **all selected pages** (e.g. every page of a multi-page PDF) into each record.
- Generation runs in the background on several threads, with a progress bar and time estimate. **Cancel** keeps everything finished so far (download it as a ZIP) and **Resume** continues from the next record. Reloading the page reattaches to a running job. Unmapped fields are left blank, with a warning.
- Output: ZIP of forms, `manifest.csv`, `annotations.jsonl` and `annotations/form_NNNNN.json`.

## Code layout
- `app.py`: Flask routes.
- `render.py`: renderer used by live preview, preview and generation; scan effects; answer data.
- `detect.py`: field auto-detection.
- `identifiers.py`: synthetic data, PAN/Aadhaar, value formatting, checkbox rules.
- `jobs.py`: background generation jobs.
- `fonts/`: bundled fonts and their licences (DejaVu: Bitstream Vera licence; Caveat, Dancing Script: SIL OFL 1.1; Homemade Apple: Apache 2.0).

## Limitations
- Jobs are kept in memory: restarting the server forgets running jobs (finished files stay in `storage/output`).
- Detection is heuristic: always review suggestions. Dotted-line fields and very faint printed boxes may be missed.
- OCR labels are only as good as the scan; the OCR model handles English and Chinese text.
- The app binds to localhost and has no authentication. Add authentication, CSRF protection, per-user storage and upload hardening before deploying it for others. Use only synthetic or authorized data and images.
