# Lab 7 – Orchestration Kubernetes et répartition de charge avec NGINX

**Service concerné : Auth**

## Architecture

```text
Client
  |
  | HTTP :30080
  v
Répartiteur de charge NGINX (nginx:1.27)
  |
  | round-robin pondéré : 1 / 2 / 3
  +----------------------+----------------------+
  v                      v                      v
Pod Auth 1             Pod Auth 2             Pod Auth 3
poids 1                poids 2                poids 3
```

Les trois Pods Auth sont gérés par un Deployment Kubernetes. Ils sont également exposés à l’intérieur du cluster par le Service ClusterIP `auth-service`.

## Contenu du dépôt

| Fichier | Description |
| --- | --- |
| `deployment.yaml` | Deployment du service Auth avec trois réplicas |
| `service.yaml` | Service interne ClusterIP du service Auth |
| `nginx.conf` | Configuration du round-robin pondéré de NGINX |
| `nginx-deployment.yaml` | Deployment du répartiteur de charge NGINX |
| `nginx-service.yaml` | Service NodePort exposant NGINX sur le port 30080 |
| `auth-service/` | Code source du service Auth (Django), avec son `Dockerfile` et son `.dockerignore` |
Le code source de `auth-service/` inclut la lecture de la variable `AUTH_DB_PATH` (utilisée par l’image 1.1). Le lab déploie l’image `hibabounaga/auth-service:1.0`, dont le comportement par défaut est identique.

## Deployment du service Auth

Le Deployment du service Auth utilise :

- **Nom :** `auth-service`
- **Réplicas :** 3
- **Label et selector :** `app: auth-service`
- **Image :** `hibabounaga/auth-service:1.0`
- **Port du conteneur :** `8081`
- **Variable d’environnement :** `ALLOWED_HOSTS=auth-service,localhost,127.0.0.1`
- **Ressources demandées (requests) :** `100m` de CPU et `128Mi` de mémoire
- **Limites de ressources (limits) :** `250m` de CPU et `256Mi` de mémoire

Trois mesures `docker stats` sur un conteneur Auth autonome au repos ont donné **1,91 à 3,97 % de CPU** (environ `19m` à `40m`) et **75,66 à 77,86 MiB** de mémoire. Les requests couvrent cette utilisation avec une marge, tandis que les limits laissent de la place pour le démarrage et les pics de trafic sans permettre à un Pod de priver les autres de ressources.

La base SQLite reste à son emplacement par défaut et aucun volume n’est utilisé.

## Service Auth

Le Service Auth est de type **ClusterIP**, car Auth est appelé depuis l’intérieur du cluster Kubernetes et n’a pas besoin d’être exposé directement sur Internet.

- **Nom du Service :** `auth-service`
- **Port du Service :** `8081`
- **Port cible :** `8081`
- **Selector :** `app: auth-service`

## Commandes de déploiement

Active Kubernetes dans Docker Desktop, puis lance :

```powershell
kubectl get nodes
kubectl apply -f deployment.yaml
kubectl apply -f service.yaml
kubectl get deployments,pods,services
kubectl get pods -o wide
```

Le résultat attendu est un Deployment avec **3/3 réplicas prêts** et trois Pods Auth dans l’état `Running`.

Pour tester l’API Auth depuis la machine hôte :

```powershell
kubectl port-forward service/auth-service 8081:8081
```

Ensuite, dans un autre terminal, envoie une requête de connexion à :

```text
POST http://localhost:8081/api/auth/login
```

La connexion avec le compte de démonstration a renvoyé **HTTP 200** avec un jeton JWT, ce qui confirme que le point d’accès REST existant est resté fonctionnel après la migration vers Kubernetes.

## Répartition de charge avec NGINX

NGINX utilise le **round-robin pondéré**, car les serveurs de production simulés ont des capacités de traitement différentes. Les poids sont proportionnels au nombre de cœurs du processeur :

| Serveur simulé | Cœurs CPU | Poids | Requêtes attendues sur 60 |
| --- | ---: | ---: | ---: |
| B | 8 | 1 | 10 |
| D | 16 | 2 | 20 |
| E | 24 | 3 | 30 |

Il s’agit d’une simulation : dans le cluster local Docker Desktop, tous les Pods tournent sur le même nœud.

Avant de déployer NGINX, récupère les adresses IP actuelles des Pods Auth :

```powershell
kubectl get pods -o wide
```

Mets à jour les adresses des serveurs upstream dans `nginx.conf` si les adresses IP des Pods ont changé. Les adresses IP des Pods ne sont pas stables et peuvent changer chaque fois qu’un Pod est recréé.

Crée la ConfigMap et déploie NGINX :

```powershell
kubectl create configmap nginx-config --from-file=nginx.conf
kubectl apply -f nginx-deployment.yaml
kubectl apply -f nginx-service.yaml
kubectl get pods
kubectl get services
```

NGINX est exposé au moyen du NodePort `30080`.

## Test de répartition de charge

Soixante requêtes ont été envoyées par NGINX vers `/api/auth/me`, sans jeton. Elles ont toutes renvoyé **HTTP 401**, ce qui est attendu sans authentification et confirme que les requêtes ont atteint le service Auth. Pour compter les requêtes reçues par chaque Pod, chaque test utilisait un marqueur unique dans l’URL (`/api/auth/me?run=N`) et comptait les lignes correspondantes dans les logs de chaque Pod : les comptes sont donc propres à chaque test et non cumulatifs.

Les requêtes reçues par les trois Pods étaient :

| Poids | Requêtes reçues |
| ---: | ---: |
| 1 | 10 |
| 2 | 20 |
| 3 | 30 |

La répartition observée correspond donc aux poids configurés **1:2:3**.

## Test de tolérance aux pannes

Un Pod Auth a été supprimé manuellement pour simuler la panne d’une instance :

| Pod | Nom | Adresse IP |
| --- | --- | --- |
| Pod supprimé | `auth-service-747487587c-267s2` | `10.1.0.18` |
| Pod de remplacement | `auth-service-747487587c-nj7jr` | `10.1.0.21` |

Kubernetes a détecté que l’état réel était inférieur à l’état désiré de trois réplicas et a automatiquement créé un Pod de remplacement. Ce processus s’appelle la **réconciliation**.

Cependant, NGINX contenait encore l’ancienne adresse IP du Pod. Pendant le test suivant, 2 requêtes sur 12 n’ont reçu aucune réponse dans un délai de cinq secondes, et le Pod de remplacement n’a reçu aucune requête.

La solution temporaire a consisté à mettre à jour l’adresse IP dans `nginx.conf`, à mettre à jour la ConfigMap et à redémarrer NGINX :

```powershell
(Get-Content nginx.conf) -replace '10\.1\.0\.18','10.1.0.21' | Set-Content nginx.conf
kubectl create configmap nginx-config --from-file=nginx.conf --dry-run=client -o yaml | kubectl apply -f -
kubectl rollout restart deployment nginx-lb
kubectl rollout status deployment nginx-lb
```

Après cette correction, soixante requêtes ont de nouveau renvoyé HTTP 401 et ont été réparties **10 / 20 / 30**.

Une solution plus durable serait d’utiliser le Service stable `auth-service:8081` comme upstream de NGINX, même si cela ferait perdre les poids propres à chaque Pod. Une autre option serait d’utiliser un StatefulSet avec un Service headless et la résolution dynamique de NGINX, ce qui conserverait des identités de Pods stables et la répartition pondérée.

## Limite

Chaque réplica Auth possède son propre fichier de base de données SQLite. Les données ne sont donc pas partagées entre les réplicas, et les comptes créés sur un Pod sont perdus lorsque ce Pod est supprimé. Une base de données externe partagée serait nécessaire pour un déploiement en production.

## Conclusion

Ce lab montre comment Kubernetes maintient le nombre désiré de réplicas Auth, comment un Service ClusterIP fournit un point d’accès interne stable et comment NGINX peut répartir le trafic selon la capacité des serveurs. Il montre aussi une limite importante de la configuration de NGINX avec les adresses IP des Pods : après le remplacement automatique d’un Pod, la configuration du répartiteur de charge doit être mise à jour ou remplacée par un mécanisme stable de découverte des services.
