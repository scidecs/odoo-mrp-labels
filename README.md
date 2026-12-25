# MRP & Barcode Labels

Print product labels with MRP, batch and barcode. Free, LGPL-3, for Odoo 17, 18, 19 and 20, Community and Enterprise.
Published by [Scidecs](https://www.scidecs.com).

## What it adds to Odoo

Odoo's own **Print Labels** prints a product name, price, reference and barcode on a few fixed sizes, and lot labels with
the lot number. It stays as it is. This app adds:

- **MRP** and **net quantity** per product variant, and another MRP per batch when it changed.
- A label with MRP *inclusive of all taxes*, unit sale price, selling price, common name, net quantity, batch,
  manufacturing, packing and best before dates, manufacturer / packer / importer, country of origin and consumer care.
- **Your own label size** in millimetres, for rolls or A4 sheets, with the fields you want and a preview while you edit.
  Ten sizes are ready to use.
- **EAN-13, EAN-8, Code 128 or QR**, drawn as vector bars in whole printer dots for 203 and 300 dpi label printers.
- **Checks before printing**: declarations without a value, text that does not fit, barcodes too small to scan, letters
  smaller than rule 7 asks for, a selling price above the MRP.
- Labels from products, batches and transfers, with quantities and batch numbers taken from the transfer.

The PDF page is exactly the size you enter. It does not use wkhtmltopdf or any other PDF engine.

## Start

1. Open **Labels > Products** and enter the MRP, net quantity and unit.
2. Tick the products, choose **Print MRP Labels**, pick a size and the number of labels, and print.
3. In **Labels > Label Sizes**, open the sizes you use. Under *Company Details*, say whether your company is the
   manufacturer, packer, importer or marketer. Drag your usual size to the top: it is proposed first.

From a transfer, product or batch: **Print > MRP Labels**. In the print dialog, choose *Actual size* or *100 %*, and set the
printer's paper to the label size. **Print Test Page** on a label size prints borders to check the position.

Inventory users print and enter batch details. Inventory administrators change label sizes. Entering the MRP on a product
needs Odoo's own right to edit products.

## The rules behind the checks

Taken from the Legal Metrology (Packaged Commodities) Rules, 2011:

- [Book of the rules with amendments](https://consumeraffairs.gov.in/public/upload/admin/cmsfiles/whatsnews/Book_on_Legal_Metrology_Packaged_Commodities_Rules,2011_with_all_amendments_whatsnews.pdf)
  and [FAQ](https://consumeraffairs.gov.in/public/upload/admin/cmsfiles/whatsnews/FAQs_on_Packaged_Commodities,_Rules_2011_whatsnews.pdf),
  Department of Consumer Affairs.
- [Consolidated text as amended up to 13 February 2026](https://www.khaitanco.com/sites/default/files/2026-03/Legal%20Metrology%20%28Packaged%20Commodities%29%20Rules%202011.pdf),
  published by a law firm, for the amendments after the book.

| Check | Rule |
|---|---|
| Name and address of manufacturer, packer or importer; complete address with PIN code | 6(1)(a), 10 |
| Country of origin for imported goods | 6(1)(aa) |
| Net quantity, in g, ml or cm below one kg, litre or metre | 6(1)(c), 13 |
| Month and year of manufacture | 6(1)(d) |
| Best before or use by date, for products marked as needing one | 6(1)(da) |
| MRP inclusive of all taxes, in Indian currency | 6(1)(e) |
| Consumer care name, address, phone and email | 6(2) |
| Unit sale price, two decimals, left out when equal to the MRP | 6(11) |
| Smallest letter height by size of the package front | 7(2), Table I |
| Selling price not above the MRP | 18(2) |
| No checks for 10 g / 10 ml or less, or over 25 kg / 25 litres | 26(a), 3(a) |

**This helps you fill a label in. It is not legal advice and does not certify that a package complies.** Not covered:

- Food, cosmetics, medicines, medical devices, seeds, alcohol and other goods with labelling laws of their own (for
  example FSSAI licence number, ingredients and nutrition).
- The tobacco and pan masala exception in rule 26, fertiliser, cement and farm produce bags, wholesale packages,
  combination packs, dimensions, and the veg / non-veg mark on toiletries.
- Stickers: rule 6(3) does not allow a sticker to make or change a required declaration, except one with a lower MRP
  that leaves the original visible. Rule 6(9) allows labels with the declarations on imported packages.

## Limits

- Label text is in English. The label font has Latin, Greek and Cyrillic letters and the rupee sign; Hindi and other
  Indian scripts are not printed (you get a warning).
- Up to 5,000 labels per PDF.
- No ZPL. Label printers are used through their normal driver with the PDF.
- One label holds one barcode. No GS1-128 or GS1 DataMatrix.
- The MRP is shared by all companies that share a product.
- Goods measured in kg, litres or metres get one label per product or batch in a transfer; change the number before printing.
- Tested by measuring the PDF pages and by decoding every barcode type with Apple's Vision framework from pages
  rendered at 203 and 300 dpi. **Not tested on a physical label printer, on label stock or with a handheld scanner.**

## Usage reporting and update alerts

The app checks once a day for updates and critical fixes and shows them in *Labels > Updates & Alerts*. The daily report
contains an install ID, the Odoo address, company names and country, Odoo and app versions, user counts,
record counts for this app (label sizes, products with an MRP, batches with an MRP) and an alert contact if you entered
one. Never products, prices, barcodes, batches or company addresses.
Turn it off on the same screen. Each administrator gets one to-do per new version, removed after the upgrade.

After an install or upgrade from Apps, an administrator is asked once for an email or phone number for update alerts and
set-up help. *Skip* sends no contact details and is not asked again.

## Tests

`odoo-bin -d <new database> -i scidecs_mrp_labels --test-enable --test-tags /scidecs_mrp_labels --stop-after-init`

`python3 scripts/make_series.py <17|18|19|20> <folder>` writes the module for one Odoo version.
