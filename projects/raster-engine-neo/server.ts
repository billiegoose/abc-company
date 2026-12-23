import index from "./src/index.html";

const server = Bun.serve({
  hostname: "localhost",
  port: Number(process.env.PORT ?? 3000),
  routes: {
    "/*": index,
  },
  development: process.env.NODE_ENV !== "production",
});

console.log(`Raster Engine Neo: ${server.url}`);
