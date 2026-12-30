# DietHelper AI

DietHelper AI è un prototipo universitario per aiutare una famiglia a organizzare la dispensa e pianificare i pasti. Tiene conto dei profili familiari, degli allergeni e degli ingredienti disponibili, dando priorità a quelli vicini alla scadenza. La lista della spesa considera ciò che è già presente in dispensa.

## Funzionalità

- Gestione dei profili familiari e calcolo del fabbisogno energetico
- Gestione della dispensa, delle quantità e delle scadenze, compreso il periodo dopo l’apertura (PAO)
- Generazione di un piano settimanale con OR-Tools CP-SAT
- Lista della spesa differenziale rispetto alle scorte disponibili
- Suggerimenti di sostituzione degli ingredienti con controlli sugli allergeni

## Tecnologie

- Frontend: Flutter e Dart
- Backend: Python e FastAPI
- Database: PostgreSQL e SQLAlchemy
- Cache: Redis
- Pianificazione: Google OR-Tools CP-SAT
- Suggerimenti testuali: OpenAI o Groq, se configurati; in caso contrario è disponibile un fallback locale

## Struttura del repository

backend/   API, modelli, database, solver e controlli di sicurezza
frontend/  applicazione Flutter

## Avvio in locale

I comandi seguenti presuppongono che esistano le cartelle backend e frontend e che backend/requirements.txt sia presente. Se nel repository i percorsi o i nomi dei file sono diversi, aggiornarli prima di usare questa guida.

Dalla cartella principale del repository avviare PostgreSQL e Redis con docker compose up -d.

### Backend

Aprire un terminale nella cartella backend e installare le dipendenze:

pip install -r requirements.txt

Configurare la connessione PostgreSQL nelle variabili d’ambiente richieste dal progetto. Redis e le chiavi API OpenAI o Groq sono necessari solo per le rispettive funzioni opzionali.

Avviare il backend:

uvicorn main:app --reload

L’API sarà raggiungibile all’indirizzo http://127.0.0.1:8000. La documentazione interattiva degli endpoint sarà disponibile su http://127.0.0.1:8000/docs.

### Frontend

Aprire un secondo terminale nella cartella frontend ed eseguire:

flutter pub get
flutter run

Se il frontend viene eseguito su un emulatore o su un altro dispositivo, configurare nel client un indirizzo raggiungibile del backend al posto di 127.0.0.1.

## Limiti del prototipo

Il prototipo è pensato per l’esecuzione locale. Non include autenticazione né separazione dei dati tra famiglie. Il piano corrente è conservato nella memoria del backend e viene perso quando il backend si riavvia. La prima generazione del piano, o una generazione dopo modifiche ai profili, può richiedere più tempo delle generazioni successive.
