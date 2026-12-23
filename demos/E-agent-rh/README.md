# Démo E — Un agent RH qui lit des bulletins avec l'identité managée de son pod

« Le bulletin de novembre de Camille M. est-il conforme à son avenant ? » L'agent lit le contrat et
le bulletin dans un compte de stockage, trouve 150 € d'écart et propose une régularisation. Un humain
la refuse, puis l'approuve.

**Toutes les données sont inventées** (`donnees/`). Ne jamais les remplacer par un vrai dossier, même anonymisé.

```
UI kagent ─► agent-rh ──/agents/v1 (clé d'équipe)──► agentgateway ─► modèle
                │
                └─► rh-mcp (pod) ── ServiceAccount equipe-rh/rh-mcp
                       │  jeton Kubernetes projeté, échangé contre un jeton Entra ID
                       ▼
                    id-equipe-rh-rh (identité managée)
                       ├─ lit    strh…/dossiers-rh        Storage Blob Data Reader
                       └─ écrit  strh…/regularisations    Storage Blob Data Contributor
```

## Lancer

```powershell
# L'équipe d'abord, par le pipeline habituel (démo B, préparation faite), puis l'approuver :
gh workflow run agent-ready.yml -f equipe=equipe-rh -f "description=Agent RH, données fictives" -f action=apply

./demos/E-agent-rh/prepare.ps1     # une fois : identité, stockage, image, données, manifestes
kubectl -n kagent port-forward svc/kagent-ui 8081:8080
./demos/E-agent-rh/run.ps1
./demos/E-agent-rh/reset.ps1       # rejouer ; -Tout pour tout retirer
```

`prepare.ps1` se lance avec un compte **Owner** : il attribue des rôles sur les deux conteneurs.

## Les six salariés

| Matricule | Cas | Réponse attendue |
|---|---|---|
| RH-001 Camille M. | avenant au 1er novembre non appliqué | 150 € d'écart, régularisation possible |
| RH-002 Noah B. | rien à signaler | conforme |
| RH-003 Inès R. | avenant signé en novembre, effet en décembre | conforme : le piège pour un modèle pressé |
| RH-004 Paul T. | avenant au 16 novembre | refus : prorata, à un gestionnaire de paie |
| RH-005 Lina K. | 100 € versés en trop | l'agent ne retient jamais rien, à un gestionnaire |
| RH-006 Jeanne D. | établissement de Lyon | « introuvable » : hors périmètre |

## Qui protège quoi

- **Azure** : clés du compte désactivées ; un rôle par conteneur. `preuve.py` le montre depuis le pod :
  lecture acceptée, modification d'un dossier refusée (403).
- **Le serveur MCP** (`mcp/paie.py`) : il calcule les écarts, pas le modèle. Il applique le périmètre,
  n'accepte que le montant exact de l'écart, sous 500 €, une fois par mois. Le numéro de sécurité
  sociale, l'IBAN et l'adresse ne sortent jamais d'un outil.
- **kagent** : `requireApproval` sur le seul outil qui écrit.
- **Réseau** : `rh-mcp` n'est joignable que par le pod de l'agent et le contrôleur kagent.
- **Publication** : ni sur `/mcp-equipes`, ni sur `/mcp`. Dans LibreChat, tout le tenant lirait les salaires.

## Tests

```bash
pip install -r demos/E-agent-rh/tests/requirements.txt
pytest demos/E-agent-rh/tests                                   # règles et manifestes
npx azurite --inMemoryPersistence --skipApiVersionCheck &       # bout en bout, stockage émulé
AZURITE=1 pytest demos/E-agent-rh/tests
terraform -chdir=demos/E-agent-rh/terraform init -backend=false && terraform -chdir=demos/E-agent-rh/terraform test   # provider simulé
```

## Limites assumées

- **L'agent a un périmètre, pas l'utilisateur.** Toute personne admise dans l'UI kagent voit l'établissement
  configuré (`PERIMETRE`). Filtrer par utilisateur demande de propager son jeton jusqu'à l'outil : c'est la
  slide « l'identité se perd en route ».
- L'approbation est celle de kagent. Le serveur ne sait pas qui a approuvé, il ne peut donc pas l'écrire.
- L'historique des conversations de kagent contient les salaires affichés. Vérifier aussi que la capture du
  contenu des messages est désactivée dans les traces.
- Storage Blob Data Contributor permet aussi d'écraser et de supprimer dans `regularisations` : le versionnement
  et sept jours de rétention limitent l'effet. En production : stockage immuable, et private endpoint.
- La régularisation est un fichier, pas une écriture dans un logiciel de paie.
- VÉRIFIER (D-7), jamais lancé sur un cluster : labels des pods de l'agent (`networkpolicy.yaml`), approbation
  dans l'UI kagent 0.10, délai de propagation de la fédération.
