import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { DynamicProvider } from "@dynamic-labs-sdk/react-hooks";

import App from "./App";
import { WaasBootstrap } from "./auth";
import { dynamicClient } from "./dynamicClient";
import "@fontsource/anton/latin-400.css";
import "@fontsource-variable/inter/wght.css";
import "./styles.css";

const queryClient = new QueryClient();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <DynamicProvider client={dynamicClient}>
        <WaasBootstrap />
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </DynamicProvider>
    </QueryClientProvider>
  </StrictMode>,
);
