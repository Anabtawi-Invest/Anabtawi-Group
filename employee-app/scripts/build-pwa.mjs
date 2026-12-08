// Builds the web export and installs it into the Odoo PWA module.
//   node scripts/build-pwa.mjs [path/to/anabtawi_employee_app_pwa]
import { spawnSync } from 'node:child_process';
import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, renameSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const moduleDir = resolve(process.argv[2] ?? join(root, '..', 'anabtawi_employee_app_pwa'));
const target = join(moduleDir, 'static', 'employee_app');
const dist = join(root, 'dist');
const BASE = '/employee-portal';
const pkg = JSON.parse(readFileSync(join(root, 'package.json'), 'utf8'));

if (!existsSync(moduleDir)) throw new Error(`PWA module not found: ${moduleDir}`);

// 1. Export (never with the demo backend)
rmSync(dist, { recursive: true, force: true });
const expoCli = join(root, 'node_modules', 'expo', 'bin', 'cli');
const exported = spawnSync(process.execPath, [expoCli, 'export', '--platform', 'web', '--output-dir', 'dist'], {
  cwd: root,
  stdio: 'inherit',
  env: { ...process.env, EXPO_PUBLIC_MOCK: '0' },
});
if (exported.status !== 0) process.exit(exported.status ?? 1);

// 2. Replace module static output, then restore PWA icons from repo source
const iconsSrc = existsSync(join(root, 'pwa-icons'))
  ? join(root, 'pwa-icons')
  : join(target, 'icons');
const iconsTmp = join(root, '.icons-tmp');
rmSync(iconsTmp, { recursive: true, force: true });
if (existsSync(iconsSrc)) cpSync(iconsSrc, iconsTmp, { recursive: true });
rmSync(target, { recursive: true, force: true });
mkdirSync(target, { recursive: true });
cpSync(dist, target, { recursive: true });
if (existsSync(iconsTmp)) {
  cpSync(iconsTmp, join(target, 'icons'), { recursive: true });
  rmSync(iconsTmp, { recursive: true, force: true });
}

// 3. "node_modules" folders are commonly git-ignored (Odoo.sh deploys from git): rename the asset folder.
const vendorFrom = join(target, 'assets', 'node_modules');
if (existsSync(vendorFrom)) renameSync(vendorFrom, join(target, 'assets', 'vendor'));
const walk = (dir) => readdirSync(dir).flatMap((name) => {
  const full = join(dir, name);
  return statSync(full).isDirectory() ? walk(full) : [full];
});
const textFiles = walk(target).filter((file) => /\.(js|html|json|css)$/.test(file));
for (const file of textFiles) {
  const text = readFileSync(file, 'utf8');
  if (text.includes('/assets/node_modules/')) writeFileSync(file, text.replaceAll('/assets/node_modules/', '/assets/vendor/'));
}

// 4. Version = package version + content hash, so every build refreshes the service worker
const hash = createHash('sha1');
for (const file of walk(target).sort()) if (!file.endsWith('sw.js')) hash.update(readFileSync(file));
const version = `${pkg.version}-${hash.digest('hex').slice(0, 8)}`;

// 5. index.html: PWA tags + service worker registration
const indexPath = join(target, 'index.html');
let html = readFileSync(indexPath, 'utf8');
html = html
  .replace(/<meta name="viewport"[^>]*>/, '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />')
  .replace(
    '</head>',
    [
      `<link rel="manifest" href="${BASE}/manifest.webmanifest" />`,
      `<link rel="apple-touch-icon" href="${BASE}/icons/icon-192.png" />`,
      '<meta name="mobile-web-app-capable" content="yes" />',
      '<meta name="apple-mobile-web-app-capable" content="yes" />',
      '<meta name="apple-mobile-web-app-title" content="Employee" />',
      '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />',
      '<style>html,body,#root{background:#090B18}@media (prefers-color-scheme: light){html,body,#root{background:#F6F5F0}}</style>',
      '</head>',
    ].join('\n'),
  )
  .replace(
    '</body>',
    `<script>if('serviceWorker' in navigator){window.addEventListener('load',function(){navigator.serviceWorker.register('${BASE}/sw.js',{scope:'${BASE}/'}).catch(function(){})})}</script>\n</body>`,
  );
writeFileSync(indexPath, html);

// 6. Manifest
writeFileSync(
  join(target, 'manifest.webmanifest'),
  JSON.stringify(
    {
      name: 'Anabtawi Employee',
      short_name: 'Employee',
      description: 'Attendance, time off, overtime and payslips for Anabtawi Group employees.',
      id: BASE,
      start_url: BASE,
      scope: `${BASE}/`,
      display: 'standalone',
      orientation: 'portrait',
      background_color: '#090B18',
      theme_color: '#090B18',
      lang: 'en',
      icons: [
        { src: `${BASE}/icons/icon-192.png`, sizes: '192x192', type: 'image/png', purpose: 'any' },
        { src: `${BASE}/icons/icon-512.png`, sizes: '512x512', type: 'image/png', purpose: 'any' },
        { src: `${BASE}/icons/icon-512.png`, sizes: '512x512', type: 'image/png', purpose: 'maskable' },
      ],
    },
    null,
    2,
  ),
);

// 7. Service worker
writeFileSync(
  join(target, 'sw.js'),
  `// Generated by employee-app/scripts/build-pwa.mjs. Do not edit by hand.
const VERSION = ${JSON.stringify(version)};
const CACHE = 'anabtawi-employee-' + VERSION;
const BASE = ${JSON.stringify(BASE)};
const SHELL = [BASE, BASE + '/manifest.webmanifest', BASE + '/icons/icon-192.png', BASE + '/icons/icon-512.png'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin) return;
  // API responses carry personal data (payslips, attendance): never cache them.
  if (!url.pathname.startsWith(BASE)) return;

  // Pages: network first so a new release shows up, cached shell when offline.
  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request)
        .then((response) => {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put(BASE, copy));
          return response;
        })
        .catch(() => caches.match(BASE).then((cached) => cached || Response.error())),
    );
    return;
  }

  // Hashed bundles, fonts and images never change for a given URL: cache first.
  event.respondWith(
    caches.match(request).then((cached) => {
      if (cached) return cached;
      return fetch(request).then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put(request, copy));
        }
        return response;
      });
    }),
  );
});
`,
);

console.log(`\nInstalled ${walk(target).length} files into ${target}\nVersion ${version}`);
