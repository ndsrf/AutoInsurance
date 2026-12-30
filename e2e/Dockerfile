FROM mcr.microsoft.com/playwright:v1.63.0-noble
WORKDIR /e2e
RUN npm init -y > /dev/null && npm install --no-audit --no-fund playwright@1.63.0 mermaid@11.17.2
COPY portal.mjs capturas.mjs diagramas.mjs ./
CMD ["node", "portal.mjs"]
