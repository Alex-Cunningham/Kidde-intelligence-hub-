# Current version 2.2 — December 15, 2026

The DOCX backup now follows the current shared v2.1 source plus the team-installation and transfer update. It preserves 28 inline images and 87 internal navigation links. See [the team transfer procedure](../handover/TEAM_TRANSFER.md). Edit the current DOCX natively; the historical builder below is stopped by default because its v1 text would overwrite later sections. Do not use the historical rebuild commands as the current update workflow.

# Visual operating manual

Use the [shared team guide](https://truepointagency.sharepoint.com/:w:/r/sites/TruePointDocuments/_layouts/15/Doc.aspx?sourcedoc=%7B92D85CD2-2068-465E-85FE-8B4EEFB0D82E%7D&action=default) for ordinary dashboard use and troubleshooting. Start with **Find an answer** or **Contents**. Each section links back.

The November 12 reference-format edition preserves 12 question links, 23 linked sections, 81 internal links and 20 annotated screenshots. Its local print render is 44 pages; Word may paginate differently. Screenshot examples were captured November 12, 2026.

The reference-format upload to the same SharePoint document was downloaded again and is byte-identical (SHA-256 `445ef8cf0a3376cec4528b342e671fa4d1d25f31e81870d917209616e611a8ea`). It retains the requested TruePoint logo, Aptos typography, blue-green headings and branded footer, with all 81 internal links and 20 SOP figures. Word Reading View visually confirms the new TruePoint logo, blue-green title, Aptos body and version 1.4. It paginates to 46 pages; the local render is 44. The editing canvas can retain the prior layout; use View → Reading View. Internal link targets and retained images pass package checks; new-version live click-through acceptance remains pending.

Use **View → Reading View** for the team reference. If the editing canvas shows an older revision, do not recreate or reupload the document. If image-based reading-view links stall, turn on **Accessibility Mode** in the reader toolbar. The final live navigation checks passed in that mode, including the troubleshooting shortcut, Back to contents, Overview and Find an answer.

## Files in this folder

- `Kidde_Intelligence_Hub_Operating_Manual.docx`: editable backup of the shared guide.
- `manual_content.py`: procedure text.
- `truepoint-format-template.docx`: reference branding with reference body instructions removed.
- `apply_brand_format.py`: applies that branding after each rebuild, preserving the guide content and navigation.
- `build_manual.py`: document layout, bookmarks, question links and cross-reference checks.
- `build_visual_figures.py`: figure crops, separate vector highlights and captions.
- `visual-guide-assets/`: unchanged screenshot originals, composed figures and provenance hashes.
- `navigation-and-figures-verification.json`: generated link-target and figure inventory.

## Update and verify

An authorized maintainer should use a repair branch. Install `python-docx`, `Pillow`, `reportlab` and `pypdfium2` in an isolated Python environment. From this folder, run:

```sh
python build_visual_figures.py
python build_manual.py
```

The builder checks unique bookmarks, valid link targets and Word-compatible paragraph-property ordering. Preserve original screenshots; create a new dated capture when a control changes. Never edit a displayed score or source text in a screenshot. Do not capture passwords, tokens or secret values.

Render the DOCX to PDF and inspect every page for clipping, orphaned headings and readable callouts. Test a question link, a contents link and a return link in Word for the web. Upload a new version of the existing SharePoint file, preserving its document ID and permissions. Download it again and compare full text, links and embedded image hashes. Keep release status and screenshots dated; documentation does not establish that source acquisition or data publication is complete.

The scheduler, collector runtime and troubleshooting entry point are documented in [the operational walkthrough](../KIDDE_WEEKLY_AND_REPORTING.md). Do not merge the `weekly-provider-state` branch into code or reset its allowance.

For recurring failed provider runs, use [Weekly failure diagnosis and recovery](../automation/WEEKLY_FAILURE_RECOVERY.md). It explains the non-spending control check, expired prepaid authorization, provider holds and the separate publication gates.
