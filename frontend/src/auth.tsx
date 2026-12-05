import { useState } from "react";
import { connectAndVerifyWithWalletProvider } from "@dynamic-labs-sdk/client";
import { createWaasWalletAccounts, getChainsMissingWaasWalletAccounts } from "@dynamic-labs-sdk/client/waas";
import {
  useGetAvailableWalletProvidersData,
  useGetWalletAccounts,
  useLogout,
  useOnEvent,
  useSendEmailOTP,
  useUser,
  useVerifyOTP,
} from "@dynamic-labs-sdk/react-hooks";

/** After verifyOTP the wallet does not exist yet. Create missing WaaS accounts on userChanged. */
export function WaasBootstrap() {
  useOnEvent({
    event: "userChanged",
    listener: async ({ user }) => {
      if (!user) return;
      const missingChains = getChainsMissingWaasWalletAccounts();
      if (missingChains.length === 0) return;
      await createWaasWalletAccounts({ chains: missingChains });
    },
  });
  return null;
}

export function Login() {
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const { mutate: sendEmailOTP, data: otpVerification, isPending: sending, error: sendErr } = useSendEmailOTP();
  const { mutate: verifyOTP, isPending: verifying, error: verifyErr } = useVerifyOTP();
  const { data: providers = [] } = useGetAvailableWalletProvidersData();

  const fail = err || (sendErr ? String((sendErr as Error).message ?? sendErr) : null)
    || (verifyErr ? String((verifyErr as Error).message ?? verifyErr) : null);

  return (
    <div className="login">
      <h1>Sign in</h1>
      <p className="muted">Only registered users can use the Aristotle agent. Sign in with email or connect a wallet.</p>
      {!otpVerification ? (
        <div className="form">
          <label>
            Email
            <input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" type="email" autoComplete="email" />
          </label>
          <button disabled={!email || sending} onClick={() => { setErr(null); sendEmailOTP({ email }); }}>
            {sending ? "Sending…" : "Send code"}
          </button>
        </div>
      ) : (
        <div className="form">
          <label>
            One-time code
            <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="123456" inputMode="numeric" />
          </label>
          <button disabled={!code || verifying} onClick={() => { setErr(null); verifyOTP({ otpVerification, verificationToken: code }); }}>
            {verifying ? "Verifying…" : "Verify"}
          </button>
        </div>
      )}
      <h2>Or connect a wallet</h2>
      <div className="row">
        {providers.length === 0 && <p className="muted">No injected wallets detected in this browser.</p>}
        {providers.map((provider) => (
          <button
            key={provider.key}
            onClick={() => {
              setErr(null);
              void connectAndVerifyWithWalletProvider({ walletProviderKey: provider.key }).catch((e) => {
                setErr(String(e?.message ?? e));
              });
            }}
          >
            {provider.metadata?.displayName ?? provider.key}
          </button>
        ))}
      </div>
      {fail && <div className="banner err">{fail}</div>}
    </div>
  );
}

export function SessionBar() {
  const { data: user } = useUser();
  const { data: accounts = [] } = useGetWalletAccounts();
  const { mutate: logout } = useLogout();
  const address = accounts[0]?.address;
  return (
    <span className="session">
      <span className="muted small">{user?.email ?? "signed in"}</span>
      {address && <span className="mono small" title={address}>{address.slice(0, 6)}…{address.slice(-4)}</span>}
      <button type="button" onClick={() => logout()}>Log out</button>
    </span>
  );
}
