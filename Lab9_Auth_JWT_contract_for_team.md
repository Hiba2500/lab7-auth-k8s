# Lab 9 — Contrat JWT du service Auth (version finale)

Document à partager avec l'équipe pour adapter la vérification JWT dans Gateway et dans chaque microservice (Shipping, Catalog, Inventory, Orders, Payments).

## Principe

- Auth est le seul service qui émet et signe les tokens, avec sa clé privée RS256.
- Gateway vérifie le token, puis le transmet inchangé dans l'en-tête `Authorization: Bearer <token>`.
- Chaque microservice vérifie aussi le token localement avec la clé publique d'Auth, avant d'appliquer ses propres règles (rôles, propriétaire, etc.). Une vérification faite seulement dans Gateway serait contournable par un appel direct au service.
- La clé privée reste uniquement dans Auth. Elle ne doit jamais être partagée, ni dans le groupe, ni dans le dépôt d'équipe.
- Un token valide ne doit pas être envoyé dans le groupe : toute personne qui le récupère peut l'utiliser jusqu'à son expiration.

## Clé publique

Endpoint Auth :

```text
GET /api/auth/public-key
```

Réponse JSON, avec exactement ces champs :

```json
{
  "algorithm": "RS256",
  "issuer": "msoa-auth",
  "audience": "msoa-api",
  "publicKey": "-----BEGIN PUBLIC KEY-----\n...\n-----END PUBLIC KEY-----\n"
}
```

Le champ `publicKey` contient la clé publique au format PEM.

- Un parseur JSON standard (`json.loads`, `response.json()`, `JSON.parse`, Jackson...) convertit lui-même les `\n` en vrais sauts de ligne : utilisez alors la valeur telle quelle.
- Ne remplacez les `\n` à la main que si vous copiez la chaîne brute (avec les antislash) dans un fichier ou dans une variable d'environnement.
- Récupérez la clé au démarrage du service et gardez-la en cache. Relisez-la seulement si une vérification de signature échoue, au cas où la clé aurait changé.

Le même contenu est fourni en fichier joint : `jwt-public.pem`.

- C'est une clé publique : sa première ligne est `-----BEGIN PUBLIC KEY-----`. Elle peut être partagée et mise dans le dépôt commun.
- Avant de joindre un fichier, vérifiez sa première ligne. Un fichier dont la première ligne contient `PRIVATE` est la clé privée : ne le partagez jamais.

## Contrôler que vous avez la bonne clé

Une clé différente de celle d'Auth fait rejeter tous les tokens, avec un message qui ne dit pas pourquoi. Comparez l'empreinte de votre clé publique avec celle communiquée par Auth dans le message d'accompagnement. L'empreinte porte sur le contenu binaire (DER) de la clé : elle ne dépend pas des fins de ligne Windows ou Linux, ni de la façon dont la clé a été copiée.

```text
openssl pkey -pubin -in jwt-public.pem -outform DER | openssl dgst -sha256
```

Sans OpenSSL installé, avec Docker :

```text
docker run --rm -v ${PWD}:/k --entrypoint sh alpine/openssl -c "openssl pkey -pubin -in /k/jwt-public.pem -outform DER | openssl dgst -sha256"
```

Si les empreintes diffèrent, rechargez la clé depuis `GET /api/auth/public-key` : c'est la référence.

## Claims du token

| Claim | Valeur |
|---|---|
| `iss` | `msoa-auth` |
| `aud` | `msoa-api` |
| `sub` | identifiant de l'utilisateur |
| `user_id` | identifiant de l'utilisateur (même valeur que `sub`) |
| `role` | `CUSTOMER` ou `ADMIN` (en majuscules, exactement ces valeurs) |
| `token_type` | `access` |
| `iat` | date d'émission |
| `exp` | date d'expiration, 30 minutes après l'émission |
| `jti` | identifiant unique du token |

Algorithme de signature : **RS256** uniquement. Refuser tout autre algorithme, y compris `none` et HS256 : fixez la liste des algorithmes acceptés dans votre bibliothèque (`algorithms=["RS256"]` ou équivalent), sans la déduire de l'en-tête du token.

## Vérification à faire dans chaque service

1. Lire le token dans l'en-tête `Authorization: Bearer <token>`. Absent ou mal formé : répondre **401**.
2. Vérifier la signature RS256 avec la clé publique d'Auth. Signature invalide : **401**.
3. Vérifier `iss = msoa-auth` et `aud = msoa-api`. Sinon : **401**.
4. Vérifier que `exp` n'est pas dépassée (durée de vie : 30 minutes). Token expiré : **401**. Une tolérance d'horloge de 30 à 60 secondes est acceptable.
5. Vérifier `token_type = access` (recommandé). Sinon : **401**.
6. Lire le claim `role` (`CUSTOMER` ou `ADMIN`) et `sub` / `user_id`, puis appliquer les règles du service. Rôle insuffisant : **403**.

## Obtenir un token de test

Chaque membre génère son propre token de test, sans qu'un token circule dans le groupe :

1. Créer un compte de test : `POST /api/auth/register` avec `name`, `email` et `password`.
2. Se connecter : `POST /api/auth/login` avec `email` et `password`. La réponse contient le champ `token`.
3. Ce token a le rôle `CUSTOMER`.

Pour un token `ADMIN` de test, chacun promeut son propre compte de test dans son environnement local, puis se reconnecte (le rôle est écrit dans le token au moment du login) :

```text
# Kubernetes
kubectl exec deploy/auth-service -- python manage.py shell -c "from accounts.models import User; u=User.objects.get(email='VOTRE_EMAIL_DE_TEST'); u.role='ADMIN'; u.save()"

# Docker Compose
docker compose exec auth-service python manage.py shell -c "from accounts.models import User; u=User.objects.get(email='VOTRE_EMAIL_DE_TEST'); u.role='ADMIN'; u.save()"
```

Remplacez `VOTRE_EMAIL_DE_TEST` par l'e-mail du compte créé à l'étape 1. Un token fourni par une autre personne expirerait au bout de 30 minutes : cette méthode est donc plus fiable.

## Limites connues (à connaître pour les tests)

- Le token est valide jusqu'à son expiration, même après un logout : il n'y a pas de liste de révocation.
- Le rôle est écrit dans le token au login : un changement de rôle ne s'applique qu'après un nouveau login ou l'expiration du token (30 minutes au plus).
- Il n'y a pas de `kid` : un changement de clé demande de redéployer Auth et de relire la clé publique dans tous les services.
- Les anciens tokens HS256 (avant le 29 décembre) sont invalides : un nouveau login est nécessaire.

## Résultats déjà prouvés côté Auth (29 décembre 2026)

Tests sur l'endpoint protégé `GET /api/auth/users`, image `hibabounaga/auth-service:2.2` :

- Sans token : **401**
- Token invalide : **401**
- Token `CUSTOMER` : **403**
- Token `ADMIN` : **200**

Endpoint `GET /api/auth/public-key` vérifié : `algorithm=RS256`, `issuer=msoa-auth`, `audience=msoa-api`, clé publique présente.

Tests à ajouter après exécution : token expiré (401) et token dont le rôle a été modifié sans nouvelle signature (401).
