# Twiggy Genie Web

## Setup

```cmd
cd /d G:\Genie_web_app\twiggy\web
npm install
copy .env.example .env
npm run dev
```

Set `VITE_API_BASE_URL` in `.env` to the FastAPI origin, for example `http://localhost:8000`.

## Validation

```cmd
npm test
npm run build
npm run preview
```

The bearer token is held in React memory only. It is not written to browser storage.

## Backend-safe limits

- Order preview requires `user_lat` and `user_lng`; the profile/address contract does not supply coordinates.
- Preview and place controls are intentionally blocked until a coordinate source exists.
- No UI value is calculated or substituted for a server total, ETA, quantity, status, or confirmation ID.
