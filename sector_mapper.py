
import json
import os
import sys

# Define the comprehensive mapping based on Screener.in industries
INDUSTRY_TO_SECTOR = {
    "2/3 Wheelers": "Automobile and Auto Components",
    "Abrasives & Bearings": "Capital Goods",
    "Advertising & Media Agencies": "Media, Entertainment & Publication",
    "Aerospace & Defense": "Capital Goods",
    "Agricultural & Farm Machinery": "Capital Goods",
    "Agrochemicals": "Chemicals",
    "Airline": "Services",
    "Airport & Airport services": "Services",
    "Aluminium": "Metals & Mining",
    "Aluminium, Copper & Zinc Products": "Metals & Mining",
    "Amusement Parks/ Other Recreation": "Consumer Services",
    "Animal Feed": "Fast Moving Consumer Goods",
    "Aquaculture": "Fast Moving Consumer Goods",
    "Auto Components & Equipments": "Automobile and Auto Components",
    "Automobile Dealers": "Automobile and Auto Components",
    "Bank - Private": "Financial Services",
    "Bank - Public": "Financial Services",
    "Batteries": "Automobile and Auto Components",
    "Beverages": "Fast Moving Consumer Goods",
    "Biotechnology": "Healthcare",
    "Breweries & Distilleries": "Fast Moving Consumer Goods",
    "Business Process Outsourcing (BPO)/ KPO": "Information Technology",
    "Cables - Electricals": "Capital Goods",
    "Carbon Black": "Chemicals",
    "Castings & Forgings": "Capital Goods",
    "Cement & Cement Products": "Construction Materials",
    "Ceramic Products": "Construction Materials",
    "Chemicals": "Chemicals",
    "Cigarettes & Tobacco Products": "Fast Moving Consumer Goods",
    "Civil Construction": "Construction",
    "Coal": "Metals & Mining",
    "Commercial Vehicles": "Automobile and Auto Components",
    "Commodity Chemicals": "Chemicals",
    "Compressors, Pumps & Diesel Engines": "Capital Goods",
    "Computer Hardware & Equipment": "Information Technology",
    "Construction Vehicles": "Capital Goods",
    "Consulting Services": "Services",
    "Consumer Electronics": "Consumer Durables",
    "Consumer Food": "Fast Moving Consumer Goods",
    "Containers & Packaging": "Capital Goods",
    "Copper": "Metals & Mining",
    "Courier, Logistics & Supply Chain": "Services",
    "Cycles": "Automobile and Auto Components",
    "Dairy Products": "Fast Moving Consumer Goods",
    "Dealers-Commercial Vehicles, Tractors, Construction Vehicles": "Capital Goods",
    "Department Stores": "Consumer Services",
    "Diversified Commercial Services": "Services",
    "Diversified Metals": "Metals & Mining",
    "Diversified Retail": "Consumer Services",
    "Dredging": "Services",
    "Dyes & Pigments": "Chemicals",
    "E-Commerce/App based Aggregator": "Consumer Services",
    "E-learning": "Consumer Services",
    "Edible Oil": "Fast Moving Consumer Goods",
    "Education": "Consumer Services",
    "Electric Power Transmission": "Power",
    "Electrodes & Refractories": "Capital Goods",
    "Electronic Goods": "Consumer Durables",
    "Electronics - Components": "Capital Goods",
    "Engineering - Industrial Equipments": "Capital Goods",
    "Engineering - Procurement & Construction": "Construction",
    "Entertainment": "Media, Entertainment & Publication",
    "Exchanges & Data Platforms": "Financial Services",
    "Explosives": "Chemicals",
    "Fertilizers": "Chemicals",
    "Film Production, Distribution & Exhibition": "Media, Entertainment & Publication",
    "Financial Institution": "Financial Services",
    "Financial Services": "Financial Services",
    "FMCG": "Fast Moving Consumer Goods",
    "Footwear": "Consumer Durables",
    "Furniture, Home Furnishing": "Consumer Durables",
    "Garments & Apparels": "Textiles",
    "Gas Distribution": "Oil, Gas & Consumable Fuels",
    "Gems, Jewellery And Watches": "Consumer Durables",
    "General Insurance": "Financial Services",
    "Glass - Consumer": "Consumer Durables",
    "Glass - Industrial": "Capital Goods",
    "Granite & Marble": "Construction Materials",
    "Healthcare Service Provider": "Healthcare",
    "Holding Company": "Financial Services",
    "Hospital": "Healthcare",
    "Hotels & Resorts": "Consumer Services",
    "Household Appliances": "Consumer Durables",
    "Household Products": "Fast Moving Consumer Goods",
    "Housing Finance Company": "Financial Services",
    "IT - Hardware": "Information Technology",
    "IT - Software": "Information Technology",
    "IT Enabled Services": "Information Technology",
    "Industrial Gases": "Chemicals",
    "Industrial Products": "Capital Goods",
    "Infrastructure Investment Trusts (InvITs)": "Services",
    "Insurance": "Financial Services",
    "Investment Company": "Financial Services",
    "Iron & Steel": "Metals & Mining",
    "Iron & Steel Products": "Capital Goods",
    "LPG/CNG/PNG/LNG Supplier": "Oil, Gas & Consumable Fuels",
    "Labs & Life Sciences Services": "Healthcare",
    "Laminates/Decoratives": "Construction Materials",
    "Leather And Leather Products": "Consumer Durables",
    "Life Insurance": "Financial Services",
    "Logistics Solution Provider": "Services",
    "Lubricants": "Oil, Gas & Consumable Fuels",
    "Meat Products including Poultry": "Fast Moving Consumer Goods",
    "Media & Entertainment": "Media, Entertainment & Publication",
    "Medical Equipment & Supplies": "Healthcare",
    "Metals - Non Ferrous": "Metals & Mining",
    "Mining": "Metals & Mining",
    "Miscellaneous": "Others",
    "Motorcycles & Mopeds": "Automobile and Auto Components",
    "Non Banking Financial Company (NBFC)": "Financial Services",
    "Oil Exploration & Production": "Oil, Gas & Consumable Fuels",
    "Online Media": "Media, Entertainment & Publication",
    "Other Agricultural Products": "Fast Moving Consumer Goods",
    "Other Construction Materials": "Construction Materials",
    "Other Electrical Equipment": "Capital Goods",
    "Other Financial Services": "Financial Services",
    "Other Industrial Products": "Capital Goods",
    "Other Textile Products": "Textiles",
    "Packaging": "Capital Goods",
    "Paints": "Consumer Durables",
    "Paper & Paper Products": "Forest Materials",
    "Passenger Cars & Utility Vehicles": "Automobile and Auto Components",
    "Personal Care": "Fast Moving Consumer Goods",
    "Pesticides & Agrochemicals": "Chemicals",
    "Petrochemicals": "Chemicals",
    "Pharmaceuticals": "Healthcare",
    "Plastic Products - Consumer": "Consumer Durables",
    "Plastic Products - Industrial": "Capital Goods",
    "Plywood Boards/ Laminates": "Construction Materials",
    "Ports & Port Services": "Services",
    "Power - Generation": "Power",
    "Power - Transmission": "Power",
    "Power Generation": "Power",
    "Print Media": "Media, Entertainment & Publication",
    "Printing & Stationery": "Consumer Services",
    "Private Sector Bank": "Financial Services",
    "Public Sector Bank": "Financial Services",
    "Railways Wagons": "Capital Goods",
    "Real Estate Investment Trusts (REITs)": "Realty",
    "Realty": "Realty",
    "Refineries & Marketing": "Oil, Gas & Consumable Fuels",
    "Refractories": "Capital Goods",
    "Renewable Energy": "Power",
    "Residential, Commercial Projects": "Realty",
    "Restaurants": "Consumer Services",
    "Road AssetsToll, Annuity, Hybrid-Annuity": "Services",
    "Road Transport": "Services",
    "Rubber": "Capital Goods",
    "Sanitary Ware": "Construction Materials",
    "Seafood": "Fast Moving Consumer Goods",
    "Ship Building": "Capital Goods",
    "Shipping": "Services",
    "Software Products": "Information Technology",
    "Speciality Retail": "Consumer Services",
    "Specialty Chemicals": "Chemicals",
    "Sponge Iron": "Metals & Mining",
    "Stationery": "Consumer Services",
    "Steel": "Metals & Mining",
    "Stockbroking & Allied": "Financial Services",
    "Sugar": "Fast Moving Consumer Goods",
    "Tea & Coffee": "Fast Moving Consumer Goods",
    "Telecom -  Equipment & Accessories": "Telecommunication",
    "Telecom - Cellular & Fixed line services": "Telecommunication",
    "Telecom - Infrastructure": "Telecommunication",
    "Textiles": "Textiles",
    "Tobacco Products": "Fast Moving Consumer Goods",
    "Tour, Travel Related Services": "Consumer Services",
    "Trading & Distributors": "Services",
    "Trading - Chemicals": "Chemicals",
    "Trading - Metals": "Metals & Mining",
    "Transport - Logistics": "Services",
    "Travel Agency": "Consumer Services",
    "Tyres & Rubber Products": "Automobile and Auto Components",
    "Vegetable Oils & Products": "Fast Moving Consumer Goods",
    "Waste Management": "Services",
    "Water Supply & Management": "Utilities",
    "Wood & Wood Products": "Forest Materials"
}

def upadte_cache():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    industry_metadata_file = os.path.join(script_dir, "industry_metadata.json")
    industry_cache_file = os.path.join(script_dir, "industry_cache.json")

    print(f"Loading metadata from {industry_metadata_file}...")
    try:
        with open(industry_metadata_file, 'r') as f:
            metadata = json.load(f)
    except Exception as e:
        print(f"Error reading metadata: {e}")
        return

    print(f"Loading cache from {industry_cache_file}...")
    try:
        with open(industry_cache_file, 'r') as f:
            cache = json.load(f)
    except Exception as e:
        print(f"Cache not found or invalid, creating new... ({e})")
        cache = {}

    updates = 0
    # 1. Update from Metadata (ensure all scraped companies are in cache)
    for ind in metadata:
        ind_name = ind['name']
        sector = INDUSTRY_TO_SECTOR.get(ind_name, "Others")
        
        for symbol in ind.get('companies', []):
            if symbol not in cache:
                cache[symbol] = {}
            
            # Update Industry if missing or different
            if cache[symbol].get('Industry') != ind_name:
                cache[symbol]['Industry'] = ind_name
                updates += 1
            
            # Update Sector if missing or different
            if cache[symbol].get('Sector') != sector:
                cache[symbol]['Sector'] = sector
                updates += 1

    # 2. Update existing cache entries (fix missing sectors based on Industry)
    for symbol, data in cache.items():
        ind_name = data.get('Industry')
        if ind_name:
            sector = INDUSTRY_TO_SECTOR.get(ind_name)
            if sector and data.get('Sector') != sector:
                data['Sector'] = sector
                updates += 1
            elif not sector and not data.get('Sector'):
                # Try partial match or manual override
                pass

    print(f"Total field updates: {updates}")
    
    print(f"Saving updated cache to {industry_cache_file}...")
    with open(industry_cache_file, 'w') as f:
        json.dump(cache, f, indent=4)
    print("Done.")

if __name__ == "__main__":
    upadte_cache()
