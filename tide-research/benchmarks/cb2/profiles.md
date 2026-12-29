# CB-2 paired profiles

Median of three trial medians after one warm-up per case. Times in ms. Peak traced bytes and retained blocks apply to a separate decode. Held variants include one extra provenance-bearing fact on the hot path.

|Arm|Base fanout|Held|Service|Decode|Fresh output|Peak bytes|Blocks|
|---|---:|---|---|---:|---:|---:|---:|
|original|10|False|hot|0.599|3.8|5580|75|
|original|10|False|sel0|0.09|3.055|1719|13|
|original|10|True|hot|0.725|4.348|7128|96|
|original|10|True|sel0|0.097|3.415|1719|13|
|original|100|False|hot|6.005|11.716|43866|706|
|original|100|False|sel0|0.116|4.094|1719|13|
|original|100|True|hot|6.984|12.123|48414|727|
|original|100|True|sel0|0.121|4.007|1719|13|
|original|1000|False|hot|57.036|80.68|429452|7073|
|original|1000|False|sel0|0.093|3.028|1719|14|
|original|1000|True|hot|63.583|93.599|471800|7200|
|original|1000|True|sel0|0.112|4.001|1719|13|
|identifier|10|False|hot|0.542|4.039|6030|84|
|identifier|10|False|sel0|0.094|3.496|1719|13|
|identifier|10|True|hot|0.617|4.132|7128|96|
|identifier|10|True|sel0|0.075|2.906|1719|13|
|identifier|100|False|hot|5.197|12.44|43916|706|
|identifier|100|False|sel0|0.072|2.838|1719|13|
|identifier|100|True|hot|5.483|11.798|52864|816|
|identifier|100|True|sel0|0.074|2.869|1719|13|
|identifier|1000|False|hot|47.734|71.498|427402|7031|
|identifier|1000|False|sel0|0.123|4.003|1719|14|
|identifier|1000|True|hot|48.091|67.604|465500|7074|
|identifier|1000|True|sel0|0.098|3.769|1719|13|
|empty|10|False|hot|0.512|3.906|5442|75|
|empty|10|False|sel0|0.092|3.245|1531|12|
|empty|10|True|hot|0.85|6.088|7058|97|
|empty|10|True|sel0|0.086|3.693|1531|12|
|empty|100|False|hot|5.689|11.223|46058|754|
|empty|100|False|sel0|0.138|5.21|1531|12|
|empty|100|True|hot|6.122|13.593|51144|784|
|empty|100|True|sel0|0.126|5.785|1531|12|
|empty|1000|False|hot|60.825|88.071|428844|7065|
|empty|1000|False|sel0|0.105|3.921|1531|13|
|empty|1000|True|hot|64.947|95.032|469080|7148|
|empty|1000|True|sel0|0.106|4.072|1531|12|
|both|10|False|hot|0.546|5.182|5442|75|
|both|10|False|sel0|0.096|3.663|1531|12|
|both|10|True|hot|0.599|5.527|6808|92|
|both|10|True|sel0|0.111|4.245|1531|12|
|both|100|False|hot|4.049|11.845|43608|705|
|both|100|False|sel0|0.101|3.967|1531|12|
|both|100|True|hot|4.767|12.482|52144|804|
|both|100|True|sel0|0.134|4.693|1531|12|
|both|1000|False|hot|47.021|78.215|426894|7026|
|both|1000|False|sel0|0.104|4.097|1531|13|
|both|1000|True|hot|47.96|79.486|465230|7071|
|both|1000|True|sel0|0.088|3.665|1531|12|
