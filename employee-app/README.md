# Anabtawi Employee App (v2)

One Expo / React Native codebase that ships as **iOS app, Android app and the web PWA** served by Odoo at `/employee-portal`.

- Employee: check in/out (GPS), time off (full day, half day, hours), overtime, payslips (PDF), profile, one-time code, change password.
- Manager: Approvals tab (direct reports / Extra Hours assignees) for team time off and Extra Hours unlock — not Approvals-app overtime.
- English and Arabic (RTL), light and dark theme, design tokens in `src/theme/tokens.ts`.
- Talks to the `anabtawi_mobile_api` Odoo module (`/anabtawi/mobile/*`).

## Develop

```bash
npm install
cp .env.example .env.local      # set EXPO_PUBLIC_API_URL=https://your-odoo-host
npm run web                     # or: npm run ios / npm run android
```

`EXPO_PUBLIC_MOCK=1` in `.env.local` runs the UI against built-in demo data (no server needed).
Never set it for a release build; `npm run build:pwa` forces it off.

## Release

| Target | Command |
|---|---|
| Web / PWA into the Odoo module | `npm run build:pwa` (writes `../anabtawi_employee_app_pwa/static/employee_app`) |
| Android APK (internal) | `npx eas build -p android --profile preview` |
| Store builds | `npx eas build --profile production` then `npx eas submit` |

Set `EXPO_PUBLIC_API_URL` in `eas.json` first. Bundle id / package: `com.anabtawi.employee`.

After `build:pwa`, deploy the Odoo modules and upgrade `anabtawi_mobile_api` and `anabtawi_employee_app_pwa`.

## Publishing an update

1. Raise `version` in `app.json` (e.g. 2.0.2) and run the checks: `npm run typecheck`.
2. Web / PWA: `npm run build:pwa`, push `anabtawi_employee_app_pwa`, upgrade the module. Devices update when reopened online.
3. Android: `npx eas-cli build --platform android --profile preview --non-interactive`, download the APK from the build link, copy it to `anabtawi_mobile_api/static/apk/employee_app_latest.apk` (or host it elsewhere and set `anabtawi_mobile.download_url`).
4. In Odoo (Settings > Technical > System Parameters) set `anabtawi_mobile.latest_version` to the new version. Employees on 2.0.1+ see an "Update available" banner. Set `anabtawi_mobile.min_version` (or `force_update` = True) to block older versions.
5. Phones running 2.0.0 have no update check: install 2.0.1 on them manually once.
