FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG VITE_API_BASE_URL=/api/v1
ARG PUBLIC_SITE_URL=
# Optional only for a build environment that can reach a running API.
# Compose deliberately does not set this: the backend is not reachable while
# the frontend image is being built. Use scripts/prerender-postdeploy.sh.
ARG PRERENDER_API_URL=
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
ENV PUBLIC_SITE_URL=$PUBLIC_SITE_URL
ENV PRERENDER_API_URL=$PRERENDER_API_URL
RUN npm run build && npm run prerender

FROM nginx:1.27-alpine
COPY deploy-nginx.conf /etc/nginx/conf.d/default.conf
COPY nginx-security-headers.conf /etc/nginx/snippets/security-headers.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
