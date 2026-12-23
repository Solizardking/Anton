import { useEffect, useState, type FormEvent } from "react";
import { connectAndVerifyWithWalletProvider } from "@dynamic-labs-sdk/client";
import { createWaasWalletAccounts, getChainsMissingWaasWalletAccounts } from "@dynamic-labs-sdk/client/waas";
import { SIGN_IN_SET_UP } from "./dynamicClient";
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

export function Login({ ready }: { ready: boolean }) {
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [slow, setSlow] = useState(false);
  const { mutate: sendEmailOTP, data: otpVerification, isPending: sending, error: sendErr } = useSendEmailOTP();
  const { mutate: verifyOTP, isPending: verifying, error: verifyErr } = useVerifyOTP();
  const { data: providers = [] } = useGetAvailableWalletProvidersData();
  useEffect(() => {
    const timer = window.setTimeout(() => setSlow(true), 10_000);
    return () => window.clearTimeout(timer);
  }, []);

  const text = (e: unknown) => String((e as Error)?.message ?? e);
  const fail = err ?? (sendErr ? text(sendErr) : verifyErr ? text(verifyErr) : null);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setErr(null);
    if (otpVerification) verifyOTP({ otpVerification, verificationToken: code.trim() });
    else sendEmailOTP({ email: email.trim() });
  };

  if (!SIGN_IN_SET_UP) {
    return (
      <div className="card login" id="sign-in">
        <h2>Sign in</h2>
        <div className="banner warn">Sign-in is not set up here. Whoever runs this copy has to set DYNAMIC_ENVIRONMENT_ID and build it again.</div>
      </div>
    );
  }

  return (
    <div className="card login" id="sign-in">
      <h2>Sign in</h2>
      <form className="form" onSubmit={submit}>
        {!otpVerification ? (
          <label>Email
            <input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" type="email" autoComplete="email" required />
          </label>
        ) : (
          <label>Code we sent to {email}
            <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="123456" inputMode="numeric" autoComplete="one-time-code" required autoFocus />
          </label>
        )}
        <button className="primary" disabled={!ready || sending || verifying}>
          {otpVerification ? (verifying ? "Checking…" : "Sign in") : (sending ? "Sending…" : "Email me a code")}
        </button>
      </form>
      {providers.length > 0 && (
        <>
          <p className="muted small">Or use a wallet</p>
          <div className="row">
            {providers.map((provider) => (
              <button
                key={provider.key} type="button" disabled={!ready}
                onClick={() => {
                  setErr(null);
                  void connectAndVerifyWithWalletProvider({ walletProviderKey: provider.key }).catch((e) => setErr(text(e)));
                }}
              >
                {provider.metadata?.displayName ?? provider.key}
              </button>
            ))}
          </div>
        </>
      )}
      {!ready && slow && <div className="banner warn">Sign-in has not loaded. Check your connection or ad blocker, then reload.</div>}
      {fail && <div className="banner err" role="alert">{fail}</div>}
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
