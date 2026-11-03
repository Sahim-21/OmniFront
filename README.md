# Minimalist Dark-Mode Offline AI Chatbot UI

A high-fidelity, "anti-gravity" glassmorphic chatbot interface designed for offline RAG (Retrieval-Augmented Generation) applications. Built with **React 19**, **Vite 8**, and **Tailwind CSS v4**.

## Key Design Principles (Anti-Gravity Aesthetic)
- **Glassmorphic Panels**: Floating, translucent cards using backdrop filters, thin borders (`border-white/5`), and deep custom ambient shadows.
- **Organic Flow**: Soft glows, rounded shapes (pill-shaped buttons and inputs), and generous spacing.
- **Deep Palette**: Dark `#0f1115` base, offset by rich glass panel fills, with a vibrant emerald-green accent highlighting local/offline security states and primary actions.
- **Responsive Layout**: No edge-to-edge container locking. Everything floats elegantly.

## Structure
- [index.html](index.html): HTML entry point.
- [src/main.jsx](src/main.jsx): React mounter and routes.
- [src/App.jsx](src/App.jsx): The chat interface: conversations, documents, voice and message list.
- [src/api/client.js](src/api/client.js): The one place that calls the backend (base URL, token, errors, 401 handling).
- [src/auth/](src/auth/): Login, signup and session handling against the backend.
- [src/index.css](src/index.css): Core stylesheet with Tailwind CSS v4 and the ambient glow animations.
- [backend/](backend/): The local FastAPI backend. It runs on the user's own PC and only listens on 127.0.0.1.

## Interactive Features
1. **Interactive Chat Input**: Type in the floating pill dock at the bottom and submit. It immediately clears and publishes your message.
2. **Offline Local Engine Simulation**: After sending a message, a loading state simulates the local database parsing. A simulated response is generated in ~1.2s detailing references to the active vector database.
3. **Voice Input Simulator**: Pressing the Mic icon starts a recording state (flashing red). After 3 seconds, a predefined query is simulated into the text field.
4. **Chat History Management**:
   - **Rename**: Hover over a chat item, click the pencil icon, and edit inline. Press **Enter** or click away to save.
   - **Delete**: Click the trash icon to remove the chat from the sidebar.
   - **Add Chat**: Click the **New Chat** button to start a fresh thread and name it immediately.
5. **RAG Store context**:
   - Lists active documents.
   - Hover and click the **X** icon on `Doctify_Architecture.pdf` to simulate clearing it from vector memory.

## How to Run Locally

Login now goes through the real backend, so start it first.

### 1. Backend (first time)
```bash
python -m venv backend/.venv
backend/.venv/Scripts/python -m pip install -r backend/requirements.txt
```
On macOS or Linux, use `backend/.venv/bin/python` instead.

### 2. Start the backend
```bash
backend/.venv/Scripts/python backend/run.py
```
It listens on http://127.0.0.1:8000 and keeps its database in `backend/data/` (not committed).

### 3. Start the frontend
```bash
npm run dev
```
The frontend calls `http://127.0.0.1:8000` by default. To change it, copy `.env.example` to `.env` and set `VITE_API_URL`.

### Tests
```bash
npm test
backend/.venv/Scripts/python -m pytest backend
```

### Build for Production
```bash
npm run build
```
