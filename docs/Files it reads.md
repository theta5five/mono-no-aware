# Files it reads

| File | What is taken | Watch for |
|---|---|---|
| CSV from a bank or card | date, name, amount, running balance | Choose the account when adding. Card exports with positive purchases are flipped only if the account type is credit card |
| OFX, QFX, QBO | the same, plus bank transaction IDs and the account | The most reliable format. Prefer it when your bank offers it |
| PDF statement | lines that start with a date and end with an amount | Layouts vary a lot. When a line doesn't say in or out, it is marked "hard to read" |
| Receipt: PDF, photo or text | shop, date, total, lines, gallons, odometer | If the lines don't add up to the total, it says so |
| Photo | time and place from the camera, then text | HEIC works |
| GPX | trips and points | |
| OBD2 CSV (Torque, Car Scanner style) | trip distance, top speed, coolant, fault codes, odometer | Built to the usual column names, only tested on invented logs |
| Shared file from another instance | items | Always arrives unconfirmed |
| Anything else | kept and searchable if it has text | Word and Excel files are kept but not read |

All reading happens on your machine. Nothing is sent anywhere.
