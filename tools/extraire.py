"""Extrait les fiches vendues en France de food.parquet (7,9 Go, huggingface.co/datasets/openfoodfacts/product-database).

usage : python tools/extraire.py DOSSIER_BRUT      écrit DOSSIER_BRUT/fr.parquet
"""
import sys
from pathlib import Path

import duckdb

if __name__ == "__main__":
    brut = Path(sys.argv[1])
    c = duckdb.connect()
    c.sql("set memory_limit='9GB'; set preserve_insertion_order=false; set lambda_syntax='ENABLE_SINGLE_ARROW'")
    c.sql("create macro txt(l) as coalesce(list_filter(l,x->x.lang='fr')[1].text, list_filter(l,x->x.lang='main')[1].text)")
    c.sql(f"""copy (select code, txt(product_name) nom, txt(generic_name) nom_generique, brands marques, quantity quantite,
        list_filter(ingredients_text,x->x.lang='fr')[1].text ingredients_fr, txt(ingredients_text) ingredients, allergens_tags, traces_tags,
        categories_tags, labels_tags, nutriscore_grade, unique_scans_n,
        list_transform(list_filter(nutriments,x->x.name in ('energy-kcal','sugars','proteins','salt','fat','saturated-fat','fiber')),x->{{n:x.name,v:x."100g"}}) nutri
        from '{brut / 'food.parquet'}' where list_contains(countries_tags,'en:france') and not coalesce(obsolete,false))
        to '{brut / 'fr.parquet'}' (format parquet)""")
