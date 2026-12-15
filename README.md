# ASIN Workbench

Streamlit application for evaluating US-sourced products for sale on Amazon Australia.

## Deploy to Streamlit Community Cloud

1. Create a GitHub repository, preferably private for your business app, or use an existing repository you administer.
2. Add the contents of this folder at the repository root. Preserve the `.streamlit/` folder. Lookup JSON files and the template are at the repository root. Do not upload a local `.venv` folder or source price/research reports.
3. Sign in at https://share.streamlit.io and select the workspace matching the repository owner.
4. Choose Create app, then the option to deploy your existing app from GitHub.
5. Select the repository, its branch, and `app.py` as the main file.
6. In Advanced settings choose Python 3.12, the tested Python version. No secrets are needed.
7. Deploy and wait for the application page to load. Keep access private for personal/business use unless you choose to share it.

The required files are `app.py`, `engine.py`, `excel_formulas.py`, `single_checker.py`, `name_resolver.py`, `mappings_ui.py`, `requirements.txt`, `.streamlit/config.toml`, plus `referral_fees.json`, `duty_rates.json`, and `research_template.xlsx`. The test files are included for verification.

## Use the app

### Category names, sub-categories and column headers

Both workflows share the same resolver. It recognises case, Unicode spacing, underscores, punctuation, hyphens, camel case, `&` versus `and`, and unambiguous singular/plural differences. Category names also match the Amazon AU category labels already recorded in the referral lookup. Known aliases include Health, Household & Personal Care and Kitchen & Dining.

Unknown and ambiguous names are never assigned a rate by similarity. Open **Name mappings** to inspect unresolved names, see suggestions and their existing rates, and choose the intended entry. **Apply mapping** updates both the bulk calculation and the last submitted single-ASIN calculation. Original names remain in the output, alongside Matched category, Matched sub-category, Category match and Sub-category match. Unresolved rows show Needs mapping and cannot be selected for final export.

You can review name mappings after uploading just the research list. Uppercase headers such as CATEGORY and SUB-CATEGORY, or product_type and updated_category, are recognised. Use **Research columns** to select fields when your researcher uses other headings. Duplicate/ambiguous headings require an explicit choice; columns are never chosen by position.

Single-ASIN category and sub-category controls accept names you type as well as saved entries. Choose the new option after typing your label, then submit. If it needs mapping, use Name mappings and return to the checker; submitted prices and fees are retained.

Your confirmed mappings are isolated to the current browser session. Use **Download my mappings JSON** to save them for later; import that JSON on another device or after a server/browser restart. Import merges by default; replacing the session's mappings is optional. Invalid imports are rejected in full, with existing mappings retained. Mappings do not change referral or duty rates, do not overwrite canonical lookup entries, and do not change the original first-match duty policy. Removing a mapping recalculates affected results.

### Single ASIN checker (no uploads)

Open **Single ASIN checker** and enter ASIN, category, sub-category/Product type, US Buy Box price (USD), AU Buy Box price (AUD), AU fulfilment type, package weight in grams, FBA fee and closing fee. Enter fee zero explicitly when appropriate; a blank fee is unavailable. Sales rank and brand are optional. Sales rank, if supplied, uses the leftmost comma-separated value.

Click **Calculate profitability** for applied selling price, total cost, P&L per unit, profit margin, ROI and a cost breakdown. The saved category referral and sub-category duty rules are used. Margin is profit divided by applied selling price; ROI is profit divided by total cost. These are estimates under the existing workbook rules and the values you enter, with no Amazon API lookup.

Changing sidebar settings recalculates the last submitted single-ASIN inputs. After editing the form, submit it again. Download the result as Excel or CSV. Missing/invalid required inputs show errors and hide the previous result. This mode works without uploading any bulk reports.

### Bulk workspace

Download the research template and fill only ASIN, Sub-category, Category. Upload that research list plus the US prices, AU prices, AU fee report, and package weight/sales-rank report. The original working workbook is supported; only MATCH ASIN (DEMAND & PRIORITY) is read.

Replacing reports recalculates by ASIN. US price uses the first direct match without offer filters. AU offers are filtered to buybox_winner=True before taking the first matching row. Price, seller, and fulfilment always come from that same AU row. Missing data generates explicit row errors. Old prices are never silently retained.

Referral and duty rules are bundled in JSON. Duty matches Product type/Sub-category and uses the first source-row rate. Fulfilment adjustments default to Amazon −1, FBA −1, FBM +3 AUD. Exchange rate defaults to 1.44 AUD/USD and logistics to AUD 10/kg. All may be adjusted in the sidebar.

Filter results, select final ASINs, and download Excel/CSV. Upload a previous export under Price changes to compare US price, AU price and P&L by ASIN.

Excel exports from both bulk and single-ASIN workflows contain working formulas. Edit the shaded US/AU price, weight, fulfilment, fee and duty inputs on ASIN Results or the shared exchange rate, logistics and fulfilment settings on Assumptions. Purchase cost, adjusted price, tiered referral fee, commission, duty charges, GST, logistics, total cost, profit, margin and ROI recalculate in Excel. Missing required numbers leave dependent results blank; explicit zero fees remain valid. Referral rules are included in the workbook, so no connection to the app is needed for recalculation. Category mappings, Status, Errors and Notes reflect the original app export; change ASIN/category/sub-category mappings in the app and export again. Price-comparison downloads contain formulas for their change columns. CSV downloads remain values. Initial formula results are cached so a fresh Excel export can still be uploaded for price comparison; save Excel after making changes to refresh those cached results.

Reports are transmitted to and processed by the Streamlit host when you upload them. The application does not save uploads to disk, contact Amazon APIs, or use a database. Streamlit keeps uploads, current selections and cached calculations in server memory. Browser sessions are separate, so opening the app from another device does not automatically restore your other device's uploads or selections. Keep exports if you need to resume or compare results later. Server restarts clear in-memory data.

The referral rules were extracted from your supplied workbook, with a stated reference date of 13 August 2026; they have not been independently verified against current Amazon rates.

## Verify or run locally

```sh
python -m pip install -r requirements.txt
python -m unittest -v test_engine test_name_resolver test_single_ui test_mapping_ui
python -m streamlit run app.py
```

Official deployment instructions: https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy
