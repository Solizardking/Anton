import { createDynamicClient } from "@dynamic-labs-sdk/client";
import { addBitcoinExtension } from "@dynamic-labs-sdk/bitcoin";
import { addEvmExtension } from "@dynamic-labs-sdk/evm";
import { addSolanaExtension } from "@dynamic-labs-sdk/solana";

// Public, not a secret. It is set once, as DYNAMIC_ENVIRONMENT_ID, for both the server and this build (vite.config.ts).
// There is no default, so a copy of Anton never signs people in through another site's account.
export const SIGN_IN_SET_UP = Boolean(import.meta.env.VITE_DYNAMIC_ENVIRONMENT_ID);
const DYNAMIC_ENVIRONMENT_ID = import.meta.env.VITE_DYNAMIC_ENVIRONMENT_ID || "00000000-0000-0000-0000-000000000000";

export const dynamicClient = createDynamicClient({
  environmentId: DYNAMIC_ENVIRONMENT_ID,
  metadata: {
    name: "Anton",
    // IMPORTANT: the property is `universalLink`, not `url`
    universalLink: window.location.origin,
  },
});

// Register extensions immediately after createDynamicClient(), before any component renders.
addEvmExtension();
addSolanaExtension();
addBitcoinExtension();
