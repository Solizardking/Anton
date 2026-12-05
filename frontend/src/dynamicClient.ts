import { createDynamicClient } from "@dynamic-labs-sdk/client";
import { addBitcoinExtension } from "@dynamic-labs-sdk/bitcoin";
import { addEvmExtension } from "@dynamic-labs-sdk/evm";
import { addSolanaExtension } from "@dynamic-labs-sdk/solana";

// Public sandbox environment id (not a secret).
export const DYNAMIC_ENVIRONMENT_ID = "70790161-7909-43dc-9d2b-47c67956d943";

export const dynamicClient = createDynamicClient({
  environmentId: DYNAMIC_ENVIRONMENT_ID,
  metadata: {
    name: "Aristotle agent",
    // IMPORTANT: the property is `universalLink`, not `url`
    universalLink: window.location.origin,
  },
});

// Register extensions immediately after createDynamicClient(), before any component renders.
addEvmExtension();
addSolanaExtension();
addBitcoinExtension();
