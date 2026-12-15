# FormForge Studio — one application, three tools

## Tools
1. **Form Coordinate Picker:** Upload PNG/JPG/WEBP/PDF, zoom, draw field rectangles, capture start/end X/Y, width/height in original pixels and normalized coordinates, then save the template. Supports name/text, DOB, address, gender, phone, email, photo, signature, checkbox and custom fields.
2. **FormForge Template Manager:** Browse saved templates, inspect dimensions and configured fields, and reopen a template in the Coordinate Picker.
3. **Bulk Form Generator:** Import CSV/XLS/XLSX or generate up to 10,000 Indian-style synthetic records; upload photos; drag spreadsheet headers onto fields or use dropdowns; preview and validate; generate a JPG per data row; download ZIP and CSV manifest.

The three tools are separate screens in one Flask application and share template, data and photo storage.

## Run
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python app.py
```
Open http://127.0.0.1:5000.

## Current limitations
PDF pages are separate templates and are not combined into one multi-page output per record. Output is JPG, not PDF. OCR auto-detection is not included. If no uploaded portrait is available, an illustrated placeholder is used, not a photorealistic face. App binds to localhost; add authentication, CSRF protection, per-user storage isolation and upload hardening before public deployment. Use only synthetic or authorized data/images.


## Field preview, typography and concatenation

- In Bulk Form Generator → Column Mapping, each form field supports font size (6–120 px), Sans/Serif/Monospace, Regular/Bold/Italic/Bold Italic, text alignment, vertical alignment, text color and optional wrapping.
- Choose **Concatenate columns** to combine two spreadsheet columns, for example FIRST_NAME + LAST_NAME, into one form field. The separator defaults to a space and can be changed.
- Preview saves the current mappings and typography settings before rendering, so the preview image uses the same configuration as batch output.
- Preview is shown at the largest responsive size available and preserves the generated image's aspect ratio.
- Bulk generation creates exactly one output image per data row in the active CSV/Excel file. For a file with 1,000 records, the output count is 1,000.


## Font sizing and preview behavior

Each mapped text field has a **Text fitting** setting:

- **Exact size (do not shrink):** uses the configured font size in original-image pixels. Text may overflow its selected rectangle; inspect the preview and adjust the field rectangle or size.
- **Shrink to fit field:** reduces the font only when necessary to fit the selected field.
- **Wrap at selected size:** keeps the configured font size and wraps text where multiline is enabled.

Font family and style are loaded using platform-aware font files where available. The preview is rendered at the original form image dimensions; zoom the browser or open the preview image at full size to inspect fine details.


## Live font preview (to scale)

- **Font sizes are in the form image's own pixels.** Each form is rendered at its original resolution, and every field's position and font size are computed against that image's width and height. So 40 px on a 1700 px-wide scan takes up the same share of the form in the preview as in the output.
- **Mapping screen → Live preview:** the selected template is drawn in the browser with each field's sample text, using the same font files, wrapping, shrinking and alignment rules as the server renderer. It updates immediately as you change font size (number box or slider), family, style, alignment, color, fitting or column mapping. Pick a sample row (the first 5 data rows), or see field labels if no data is loaded yet. Use **100%** to view actual image pixels, or **Fit** / **+** / **−** to zoom.
- Each field card shows its box size in pixels, the effective font and line height, and whether the text fits. Boxes that overflow are outlined in red. **Fit to box** sets the largest font size at which the sample text fits inside the selected rectangle.
- Clicking a field on the preview selects its settings card, and selecting a card highlights its field.
- In the Coordinate Picker, each text field shows its label at its font size, scaled to the current zoom.
