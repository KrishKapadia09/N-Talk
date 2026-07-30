/* eslint-env node */
import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const PROJECT_BASE = 'ntalk';
const basePath = `/${PROJECT_BASE}/`;
const apiPrefix = `/${PROJECT_BASE}/api`;

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const proxyTarget = env.VITE_BACKEND_PROXY_TARGET || 'http://127.0.0.1:8001'

  return {
    base: basePath,
    plugins: [
      tailwindcss(),
      react(),
      {
        name: 'redirect-base-middleware',
        configureServer(server) {
          server.middlewares.use((req, res, next) => {
            const host = req.headers.host || 'localhost';
            const parsedUrl = new URL(req.url, `http://${host}`);
            if (parsedUrl.pathname === `/${PROJECT_BASE}`) {
              res.writeHead(301, {
                Location: `/${PROJECT_BASE}/` + parsedUrl.search
              });
              res.end();
            } else {
              next();
            }
          });
        }
      }
    ],
    server: {
      proxy: {
        [apiPrefix]: {
          target: proxyTarget,
          changeOrigin: true,
        }
      }
    },
    build: {
      chunkSizeWarningLimit: 700,
      rollupOptions: {
        external: ['mermaid'],
        output: {
          manualChunks(id) {
            if (!id.includes('node_modules')) return

            if (id.includes('react-markdown') || id.includes('remark-gfm')) {
              return 'markdown-vendor'
            }

            if (id.includes('recharts') || id.includes('chart.js')) {
              return 'charts-vendor'
            }

            if (id.includes('axios')) {
              return 'network-vendor'
            }

            return 'misc-vendor'
          },
        },
      },
    },
  }
})
