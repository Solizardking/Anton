import { createDynamicClient } from "@dynamic-labs-sdk/client";
import { addBitcoinExtension } from "@dynamic-labs-sdk/bitcoin";
import { addEvmExtension } from "@dynamic-labs-sdk/evm";
import { addSolanaExtension } from "@dynamic-labs-sdk/solana";

// Public, not a secret. The default is the SANDBOX environment. For launch, build with
// VITE_DYNAMIC_ENVIRONMENT_ID set to the live one, and give the server the same DYNAMIC_ENVIRONMENT_ID.
export const DYNAMIC_ENVIRONMENT_ID: string =
  import.meta.env.VITE_DYNAMIC_ENVIRONMENT_ID || "70790161-7909-43dc-9d2b-47c67956d943";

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
