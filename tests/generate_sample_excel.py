"""
tests/generate_sample_excel.py
──────────────────────────────
Generates a realistic test Excel media plan matching CM360 export format.
"""

from pathlib import Path
import openpyxl

SAMPLE_XLSX = Path(__file__).parent / "sample_media_plan.xlsx"


def generate_sample_plan():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Placements"

    # Row 1: Headers (1-indexed Col 1..17)
    headers = [
        "Placement ID",            # Col 1
        "Placement Name",          # Col 2
        "Campaign ID",             # Col 3
        "Campaign Name",           # Col 4
        "Site ID",                 # Col 5
        "Site Name",               # Col 6
        "Advertiser ID",           # Col 7
        "Advertiser Name",         # Col 8
        "Start Date",              # Col 9
        "End Date",                # Col 10
        "Dimension",               # Col 11 (Size)
        "Cost Structure",          # Col 12
        "Units",                   # Col 13
        "Rate",                    # Col 14
        "Total Cost",              # Col 15
        "Status",                  # Col 16
        "Tag String",              # Col 17 (JavaScript Tag)
    ]
    ws.append(headers)

    # Placement 1: Valid Wildtrak 970x250
    tag_1 = (
        "<ins class='dcmads' style='display:inline-block;width:970px;height:250px' "
        "data-dcm-placement='N8803.Ford/B36796573.457098811' "
        "data-dcm-rendering-mode='script' "
        "data-dcm-https-only "
        "data-dcm-gdpr-applies='gdpr=${GDPR}' "
        "data-dcm-addtl-consent='addtl_consent=${ADDTL_CONSENT}' "
        "data-dcm-ltd='ltd=${LTD}' "
        "data-dcm-resettable-device-id='' "
        "data-dcm-app-id='' "
        "data-dcm-click-tracker='' "
        "data-dcm-landing-page-escapes='1'>"
        "<script src='https://www.googletagservices.com/dcm/dcmads.js'></script>"
        "</ins>"
    )
    ws.append([
        457098811,
        "f_vn_t1_ranger_oct26_ds_970x250_cpl_raq-WT",
        36796573,
        "f_vn_t1_ranger_oct26_dec26_sustain_lowerfunnel-p703",
        5021622,
        "Dantri",
        8803572,
        "Ford Vietnam Display",
        "2026-10-01",
        "2026-12-31",
        "970x250",
        "CPM",
        100000,
        15.0,
        1500.0,
        "Active",
        tag_1,
    ])

    # Placement 2: Valid XLS 300x600
    tag_2 = (
        "<ins class='dcmads' style='display:inline-block;width:300px;height:600px' "
        "data-dcm-placement='N8803.Ford/B36796573.457098850' "
        "data-dcm-rendering-mode='script' "
        "data-dcm-https-only "
        "data-dcm-gdpr-applies='gdpr=${GDPR}' "
        "data-dcm-addtl-consent='addtl_consent=${ADDTL_CONSENT}' "
        "data-dcm-ltd='ltd=${LTD}' "
        "data-dcm-resettable-device-id='' "
        "data-dcm-app-id='' "
        "data-dcm-click-tracker='' "
        "data-dcm-landing-page-escapes='1'>"
        "<script src='https://www.googletagservices.com/dcm/dcmads.js'></script>"
        "</ins>"
    )
    ws.append([
        457098850,
        "f_vn_t1_ranger_oct26_ds_300x600_cpl_raq-XLS",
        36796573,
        "f_vn_t1_ranger_oct26_dec26_sustain_lowerfunnel-p703",
        5021622,
        "VnExpress",
        8803572,
        "Ford Vietnam Display",
        "2026-10-01",
        "2026-12-31",
        "300x600",
        "CPM",
        150000,
        20.0,
        3000.0,
        "Active",
        tag_2,
    ])

    # Placement 3: Pre-check failure: Declared 300x250, but Tag declares 300x600
    tag_3 = (
        "<ins class='dcmads' style='display:inline-block;width:300px;height:600px' "
        "data-dcm-placement='N8803.Ford/B36796573.457098852' "
        "data-dcm-rendering-mode='script' "
        "data-dcm-https-only>"
        "<script src='https://www.googletagservices.com/dcm/dcmads.js'></script>"
        "</ins>"
    )
    ws.append([
        457098852,
        "f_vn_t1_ranger_oct26_ds_300x250_cpl_raq-RT",
        36796573,
        "f_vn_t1_ranger_oct26_dec26_sustain_lowerfunnel-p703",
        5021622,
        "Kenh14",
        8803572,
        "Ford Vietnam Display",
        "2026-10-01",
        "2026-12-31",
        "300x250",  # MISMATCH with 300x600 in tag_3!
        "CPM",
        80000,
        12.0,
        960.0,
        "Active",
        tag_3,
    ])

    wb.save(SAMPLE_XLSX)
    print(f"Generated sample media plan at: {SAMPLE_XLSX}")


if __name__ == "__main__":
    generate_sample_plan()
