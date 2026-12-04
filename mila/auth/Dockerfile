FROM node:20-alpine
WORKDIR /app/auth
COPY auth/package.json auth/package-lock.json ./
RUN npm ci --omit=dev
COPY auth/src ./src
COPY web /app/web
ENV NODE_ENV=production PORT=4100 WEB_ROOT=/app/web
USER node
EXPOSE 4100
CMD ["node", "src/server.js"]
