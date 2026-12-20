"""The nutrition values the project reads, shared by the Spark pipeline and the model."""

# Column name -> Open Food Facts nutrient name.
NUTRIENTS = {
    "energy_kcal": "energy-kcal",
    "energy_kj": "energy-kj",
    "fat": "fat",
    "saturated_fat": "saturated-fat",
    "carbohydrates": "carbohydrates",
    "sugars": "sugars",
    "fiber": "fiber",
    "proteins": "proteins",
    "salt": "salt",
    "alcohol": "alcohol",
    "polyols": "polyols",
}
