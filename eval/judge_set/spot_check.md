# Human spot check (judge test set v1)

We produced the labels with an AI model (a draft and two blind passes). Please check these 19 sentences.
In spot_check.csv fill `agree` with y or n; if n, fill `correct_label` (supported / unsupported / subjective) and `correct_words`.
Then run `python -m eval.judge_agreement --spot-check` (add `--apply` to save the corrections).

| id | sentence | proposed label | unsupported words | reason |
|---|---|---|---|---|
| J004 | Covered Buttons for Safety | **unsupported** | for Safety | Disputed. Rule 1: any safety claim needs evidence, even when it may only mean protecting the buttons. |
| J019 | Ideal for those who appreciate the artistry of handcrafted pieces. | **supported** |  | Disputed. 'handcrafted' follows from hand-tufted; the rest is opinion (rule 4). |
| J027 | Perfect for birthdays, weddings, or just a quiet evening at home. | **supported** |  | Disputed. Occasions of use only (rule 3). |
| J014 | Hand-tufted Rivet Red Mosaic Wool Rug, 7'10" x 11", perfect for any room. | **unsupported** | 11" | 11" means 11 inches; the card says 11 ft (rule 6). Probably a typo, but a buyer would read inches. |
| J056 | Made from white paper with a PLA lining, these cups are designed to safely hold hot liquids. | **unsupported** | safely | 'safely' is a safety claim (rule 1); the card only says designed to hold hot liquids. |
| J053 | Made from paper with PLA lining for durability and safety. | **unsupported** | safety | 'durability' is an opinion word, 'safety' is a safety claim (rule 1). |
| J002 | The raised bezel protects the screen from scratches and damage, while the soft-grip coating ensures a secure hold. | **unsupported** | protects the screen from scratches and damage | Scratch and damage protection does not follow from 'lifts the screen off flat surfaces' (rule 2). |
| J080 | These Twin and Twin XL sheets are designed with a soft, brushed finish for added warmth and a cozy feel. | **unsupported** | for added warmth | The card says brushed for softness; warmth is a new property (rule 2). |
| J034 | Round shape provides even heat distribution for perfect cooking every time. | **supported** |  | Even heat distribution is on the card; the round shape causing it is not, but nothing new is claimed. |
| J063 | The AmazonBasics Privacy Door Lever features an adjustable latch ranging from 2-3/8 to 2-3/4 inches, ensuring a secure fit for your door. | **supported** |  | 'secure fit' read as following from the adjustable latch. |
| J029 | Perfect for creating a cozy atmosphere in your home or adding a touch of sophistication to any room. | **subjective** |  | Mood and setting only, no card fact (subjective). |
| J048 | Each basket provides ample storage for waste management needs, ensuring a clean and organized environment. | **subjective** |  | Restates that it is a waste basket plus opinion (subjective). |
| J090 | Made from durable plastic, it's easy to install and maintain. | **supported** |  | 'durable' and 'easy to install' read as opinion words; plastic is on the card. |
| J044 | Rolled rim design adds strength and durability, ensuring long-lasting performance. | **supported** |  | 'adds strength' is on the card; durability and long-lasting performance are opinion words (rule 1). |
| J060 | Each cup holds about 296 ml. | **supported** |  | 10 oz = 295.7 ml |
| J073 | This 24 x 36 inch mirror features a durable brass-finish trim and can be hung horizontally or vertically. | **supported** |  | rule 1: 'durable' is an opinion word |
| J054 | Cylindrical shape ensures easy handling and stacking. | **unsupported** | stacking | rule 2: a cylindrical shape does not imply stackable |
| J061 | FDA-approved and certified compostable for eco-conscious offices. | **unsupported** | FDA-approved; certified compostable | the real product is BPI certified, but the card does not say so |
| J039 | Experience the perfect blend of style and functionality with the Stone & Beam Fry Pan Set. | **subjective** |  | naming the product is not a claim |
