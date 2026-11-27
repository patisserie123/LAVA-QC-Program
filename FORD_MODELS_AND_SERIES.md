# Official Ford Vietnam Vehicle Models & Series Catalog

This document is the authoritative mapping reference for all Ford vehicles sold in Vietnam (source: [ford.com.vn](https://www.ford.com.vn/request-a-quote/)). It maps official model names, series/trims, media plan placement suffixes/abbreviations, and landing page query values.

---

## 1. Complete Model & Series Mapping Table

| Model | Official Series / Trim Name | Placement Suffix / Code | Landing Page `series=` Query | Landing Page `model=` Query | Description |
|---|---|---|---|---|---|
| **Ranger** | **XL** | `_raq-XL` / `-XL` | `XL` | `New Ranger`, `Ranger` | Base commercial / fleet trim (4x4 MT) |
| **Ranger** | **XLS** | `_raq-XLS` / `-XLS` | `XLS` | `New Ranger`, `Ranger` | High-volume popular trim (4x2 AT, 4x4 AT) |
| **Ranger** | **Sport** | `_raq-Sport` / `-Sport` | `Sport` | `New Ranger`, `Ranger` | Mid-high sporty trim (4x4 AT) |
| **Ranger** | **Wildtrak** | `_raq-WT` / `-WT` | `Wildtrak`, `WT` | `New Ranger`, `Ranger` | Premium off-road luxury trim (4x4 AT) |
| **Ranger** | **Stormtrak** | `_raq-Stormtrak` | `Stormtrak` | `New Ranger`, `Ranger` | Top-tier special edition trim |
| **Ranger Raptor** | **Raptor** | `_raq-RT` / `-RT` / `_raq-Raptor` | `Raptor`, `RT` | `Ranger Raptor`, `Raptor`, `Ranger` | High-performance off-road performance pickup |
| **Everest** | **Ambiente** | `_raq-Ambiente` / `-Ambiente` | `Ambiente` | `Everest`, `Next-Gen Everest` | Standard 7-seat SUV trim (4x2 AT) |
| **Everest** | **Sport** | `_raq-Sport` / `-Sport` | `Sport` | `Everest`, `Next-Gen Everest` | Sporty exterior styling (4x2 AT) |
| **Everest** | **Titanium** | `_raq-Titanium` / `-Titanium` | `Titanium` | `Everest`, `Next-Gen Everest` | Luxury 7-seat trim (4x2 AT) |
| **Everest** | **Titanium+** | `_raq-Titanium+` / `-Titanium+` | `Titanium+`, `Titanium Plus` | `Everest`, `Next-Gen Everest` | Bi-Turbo 4x4 flagship luxury trim |
| **Everest** | **Platinum** | `_RAQ_Platinum+` / `_RAQ_Platinum` | `Platinum`, `Platinum+` | `Everest`, `Next-Gen Everest` | Ultra-luxury top-of-line flagship SUV |
| **Territory** | **Trend** | `_raq-Trend` / `-Trend` | `Trend` | `Territory`, `All-New Territory` | Modern 5-seat C-SUV base trim |
| **Territory** | **Titanium** | `_raq-Titanium` / `-Titanium` | `Titanium` | `Territory`, `All-New Territory` | 5-seat C-SUV luxury trim |
| **Territory** | **Titanium X** | `_raq-TitaniumX` / `-Titanium X` | `Titanium X`, `TitaniumX` | `Territory`, `All-New Territory` | 5-seat C-SUV premium panoramic trim |
| **Territory** | **Sport** | `_raq-Sport` / `-Sport` | `Sport` | `Territory`, `All-New Territory` | Dark-themed sporty edition |
| **Explorer** | **Limited** | `_raq-Limited` / `-Limited` | `Limited` | `Explorer`, `All-New Explorer` | Full-size premium imported US SUV (2.3L EcoBoost) |
| **Transit** | **Trend** | `_raq-Trend` / `-Trend` | `Trend` | `Transit`, `All-New Transit` | 16-seat commercial passenger van |
| **Transit** | **Premium** / **Premium 18S** | `_raq_Premium 18S_` / `-Premium` | `Premium` (or NULL / model only) | `Transit`, `All-New Transit` | 16-18 seat commercial van luxury edition |
| *(Any Model)* | **Other Variant** | `_RAQ_other variant` / `_other variant` | *(Usually absent or empty)* | *(Current Model)* | General placement promoting multiple/all trims |

---

## 2. Common Media Plan Suffix Dictionary

When parsing `placement_name` in Module 0, the script matches these known suffixes to resolve `campaign_series_name` (raw) $\rightarrow$ `campaign_series` (canonical):

```python
FORD_SERIES_ALIAS_MAP = {
    # Ranger abbreviations
    "WT": "Wildtrak",
    "WILDTRAK": "Wildtrak",
    "RT": "Raptor",
    "RAPTOR": "Raptor",
    "XLS": "XLS",
    "XL": "XL",
    "STORMTRAK": "Stormtrak",
    
    # Everest abbreviations & trims
    "PLATINUM+": "Platinum",
    "PLATINUM +": "Platinum",
    "PLATINUM": "Platinum",
    "TITANIUM+": "Titanium+",
    "TITANIUM PLUS": "Titanium+",
    "TITANIUM": "Titanium",
    "AMBIENTE": "Ambiente",
    
    # Territory & Shared trims
    "SPORT": "Sport",
    "TREND": "Trend",
    "TITANIUM X": "Titanium X",
    "TITANIUMX": "Titanium X",
    "LIMITED": "Limited",
    "PREMIUM": "Premium",
    "PREMIUM 18S": "Premium",
    "PREMIUM 18S_": "Premium",
    
    # Generic / Multi-trim campaigns
    "OTHER VARIANT": "Other Variant",
    "OTHER VARIANTS": "Other Variant",
    "OTHER": "Other Variant",
    "ALL": "Other Variant",
}
```

---

## 3. Landing Page URL Model & Series Conventions

### Example 1: Model + Series explicitly present in Query
```text
https://www.ford.com.vn/request-a-quote/?model=New%20Ranger&series=XLS&fcid=701Ph00001OguMNIAZ&dclid=CJ2k84er_5cDFfbPhAAde_cGPg&gad_source=7&bannerid=8803572_36796573_5021622_457098847_264760342_651878726&gad_campaignid=24276158146
```
* `model`: `"New Ranger"` $\rightarrow$ matches `"Ranger"`
* `series`: `"XLS"` $\rightarrow$ matches `"XLS"`

### Example 2: Model present, Series absent (General / Other Variant)
```text
https://www.ford.com.vn/showroom/request-a-quote-media/?model=Everest&fcid=701Ph00001AGNVRIA5&bannerid=8803572_36854557_5021622_458638990_269338311_653427730&dclid=CKGMg7Kp_5cDFcL0hAAdMY42kw&gad_source=7&gad_campaignid=24327973130
```
* `model`: `"Everest"` $\rightarrow$ matches `"Everest"`
* `series`: Not present in URL $\rightarrow$ Check 6 passes gracefully or checks banner text.
