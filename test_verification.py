"""
Test de validation approfondi pour AgriPrix
Vérifie plusieurs combinaisons de produits, régions et périodes.
"""
from app import app, donnees_referentiel
import json

client = app.test_client()

cas_de_test = [
    {
        "produit": "Oignon",
        "region": "Dakar",
        "marche": "Marché Sandaga",
        "periode_agricole": "Saison sèche",
        "annee": 2024,
        "mois": 3,
    },
    {
        "produit": "Tomate",
        "region": "Thiès",
        "marche": "Marché central de Thiès",
        "periode_agricole": "Hivernage",
        "annee": 2024,
        "mois": 8,
    },
    {
        "produit": "Arachide",
        "region": "Kaolack",
        "marche": "Marché central de Kaolack",
        "periode_agricole": "Hivernage",
        "annee": 2025,
        "mois": 10,
    },
    {
        "produit": "Riz local",
        "region": "Saint-Louis",
        "marche": "Marché Sor",
        "periode_agricole": "Saison sèche",
        "annee": 2025,
        "mois": 5,
    },
]

print("=== VALIDATION DES PRÉDICTIONS SUR DIFFÉRENTS MARCHÉS DU SÉNÉGAL ===")
for i, cas in enumerate(cas_de_test, 1):
    res = client.post('/api/predict', data=json.dumps(cas), content_type='application/json')
    assert res.status_code == 200, f"Erreur code {res.status_code} pour le cas {i}"
    data = json.loads(res.get_data(as_text=True))
    assert data["succes"] is True
    res_data = data["resultats"]
    
    print(f"\n[Test {i}] {cas['produit']} à {cas['region']} ({cas['marche']}) - {cas['periode_agricole']} {cas['mois']}/{cas['annee']}")
    print(f"  -> Prix de Gros Estimé   : {res_data['prix_gros_format']} FCFA/kg ({res_data['prix_gros']:.2f})")
    print(f"  -> Prix de Détail Estimé : {res_data['prix_detail_format']} FCFA/kg ({res_data['prix_detail']:.2f})")
    print(f"  -> Écart Gros/Détail     : {res_data['ecart_format']} FCFA/kg")
    
    # Vérifications de cohérence
    assert res_data['prix_gros'] > 0, "Prix de gros doit être positif"
    assert res_data['prix_detail'] > 0, "Prix de détail doit être positif"

print("\n=== VÉRIFICATION DU RÉFÉRENTIEL MARCHÉS PAR RÉGION ===")
for region in donnees_referentiel["regions"]:
    marches = donnees_referentiel["marches_par_region"].get(region, [])
    assert len(marches) > 0, f"Aucun marché trouvé pour {region}"
    print(f"  - {region:12} : {', '.join(marches)}")

print("\nTOUTES LES VÉRIFICATIONS SONT CONFORMES ET LES MODÈLES RÉPONDENT PARFAITEMENT !")
