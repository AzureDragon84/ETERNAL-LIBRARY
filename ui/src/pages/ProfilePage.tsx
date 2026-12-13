import { BadgeCheck, Check, Copy, KeyRound, MailCheck } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { toast } from "sonner";

import {
  useChangePassword,
  useReferralToken,
  useSendOtp,
  useUpdateName,
  useVerifyOtp,
} from "@/api/profile";
import { useAuth } from "@/auth/store";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { Spinner } from "@/components/ui/Spinner";
import { errorText } from "@/lib/errors";
import { formatDateTime } from "@/lib/format";
import { legacyAppUrl } from "@/lib/legacy";
import { tierLabel, userInitials } from "@/lib/user";

function Panel({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: React.ReactNode;
}) {
  return (
    <section className="rounded-lg border border-line bg-paper-soft/70 p-5">
      <h2 className="font-serif text-xl tracking-tight">{title}</h2>
      {description ? (
        <p className="mt-1 text-xs leading-relaxed text-ink-soft">{description}</p>
      ) : null}
      <div className="mt-4">{children}</div>
    </section>
  );
}

export function ProfilePage() {
  const { user } = useAuth();
  const updateName = useUpdateName();
  const changePassword = useChangePassword();
  const sendOtp = useSendOtp();
  const verifyOtp = useVerifyOtp();
  const referral = useReferralToken(Boolean(user));

  const [name, setName] = useState(user?.name ?? "");
  const [nameError, setNameError] = useState<string | null>(null);
  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [otpToken, setOtpToken] = useState<string | null>(null);
  const [otp, setOtp] = useState("");

  // Sync the field when the signed-in account changes, never on a background
  // /auth/me refetch that would overwrite an edit in progress.
  useEffect(() => {
    setName(user?.name ?? "");
  }, [user?.id]);

  if (!user) {
    return (
      <div className="mx-auto flex max-w-5xl items-center gap-2 py-12 text-sm text-ink-soft">
        <Spinner className="text-rust" />
        Loading your account…
      </div>
    );
  }

  const displayName = user.name?.trim() || user.email;
  const inviteToken = referral.data?.token ?? "";
  const inviteLink = inviteToken
    ? legacyAppUrl(`/signup?referrer=${encodeURIComponent(inviteToken)}`)
    : "";

  async function copy(value: string, label: string) {
    try {
      await navigator.clipboard.writeText(value);
      toast.success(`${label} copied`);
    } catch {
      toast.error("Could not copy to the clipboard");
    }
  }

  function saveName(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = name.trim();
    if (trimmed.length < 2) {
      setNameError("Use at least two characters.");
      return;
    }
    setNameError(null);
    updateName.mutate(trimmed, {
      onSuccess: () => {
        setName(trimmed);
        toast.success("Name updated");
      },
      onError: (cause) => setNameError(errorText(cause, "Could not update your name.")),
    });
  }

  function savePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!oldPassword || !newPassword) {
      setPasswordError("Enter your current and new password.");
      return;
    }
    if (newPassword.length < 6) {
      setPasswordError("The new password must be at least six characters.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordError("The new passwords do not match.");
      return;
    }
    if (newPassword === oldPassword) {
      setPasswordError("Choose a password different from the current one.");
      return;
    }
    setPasswordError(null);
    changePassword.mutate(
      { old_password: oldPassword, new_password: newPassword },
      {
        onSuccess: () => {
          setOldPassword("");
          setNewPassword("");
          setConfirmPassword("");
          toast.success("Password changed");
        },
        onError: (cause) =>
          setPasswordError(errorText(cause, "Could not change the password.")),
      },
    );
  }

  function sendCode() {
    sendOtp.mutate(undefined, {
      onSuccess: (data) => {
        setOtpToken(data.token);
        setOtp("");
        toast.success("Verification code sent to your email.");
      },
      onError: (cause) =>
        toast.error(errorText(cause, "Could not send the verification code.")),
    });
  }

  function verifyCode(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!otpToken) return;
    const code = otp.trim();
    if (!/^\d{6}$/.test(code)) {
      toast.error("Enter the six-digit code from the email.");
      return;
    }
    verifyOtp.mutate(
      { otp: code, token: otpToken },
      {
        onSuccess: () => {
          setOtpToken(null);
          setOtp("");
          toast.success("Email verified");
        },
        onError: (cause) => toast.error(errorText(cause, "Could not verify the code.")),
      },
    );
  }

  return (
    <div className="mx-auto max-w-5xl">
      <header className="flex flex-wrap items-center gap-4">
        <span className="flex size-16 shrink-0 items-center justify-center rounded-full bg-rust/10 font-serif text-2xl text-rust-deep">
          {userInitials(user.name, user.email)}
        </span>
        <div className="min-w-0">
          <h1 className="mt-2 truncate font-serif text-4xl leading-tight tracking-tight">
            {displayName}
          </h1>
          <p className="mt-1 truncate text-sm text-ink-soft">{user.email}</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 md:ml-auto">
          <span className="rounded-full border border-line bg-paper-soft px-2.5 py-1 text-[10px] font-medium uppercase tracking-wide text-ink-soft">
            {user.role}
          </span>
          <span className="rounded-full border border-line bg-paper-soft px-2.5 py-1 text-[10px] font-medium uppercase tracking-wide text-ink-soft">
            {tierLabel(user.tier)}
          </span>
          <span
            className={
              user.is_verified
                ? "inline-flex items-center gap-1 rounded-full border border-sage/30 bg-sage-soft px-2.5 py-1 text-[10px] font-medium uppercase tracking-wide text-sage"
                : "rounded-full border border-line bg-paper-soft px-2.5 py-1 text-[10px] font-medium uppercase tracking-wide text-ink-soft"
            }
          >
            {user.is_verified ? <BadgeCheck className="size-3" aria-hidden="true" /> : null}
            {user.is_verified ? "Verified" : "Unverified"}
          </span>
        </div>
      </header>

      <div className="mt-8 grid gap-5 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
        <div className="space-y-5">
          <Panel title="Account details" description="How this account identifies you.">
            <dl className="space-y-2.5 text-sm">
              <div className="flex items-baseline justify-between gap-4">
                <dt className="text-ink-faint">Email</dt>
                <dd className="truncate font-medium">{user.email}</dd>
              </div>
              <div className="flex items-baseline justify-between gap-4">
                <dt className="text-ink-faint">Role</dt>
                <dd className="font-medium capitalize">{user.role}</dd>
              </div>
              <div className="flex items-baseline justify-between gap-4">
                <dt className="text-ink-faint">Tier</dt>
                <dd className="font-medium capitalize">{tierLabel(user.tier)}</dd>
              </div>
              <div className="flex items-baseline justify-between gap-4">
                <dt className="text-ink-faint">Member since</dt>
                <dd className="font-medium">{formatDateTime(user.created_at)}</dd>
              </div>
            </dl>

            <form className="mt-5 space-y-3 border-t border-line/80 pt-4" onSubmit={saveName}>
              <Input
                label="Display name"
                value={name}
                onChange={(event) => setName(event.target.value)}
                maxLength={80}
                placeholder="Your name"
                autoComplete="name"
              />
              {nameError ? (
                <p role="alert" className="text-xs text-rust-deep">
                  {nameError}
                </p>
              ) : null}
              <Button
                type="submit"
                variant="quiet"
                disabled={updateName.isPending || name.trim() === (user.name ?? "")}
              >
                {updateName.isPending ? <Spinner /> : null}
                Save name
              </Button>
            </form>
          </Panel>

          <Panel
            title="Password"
            description="Use a strong, unique password you do not use elsewhere."
          >
            <form className="space-y-3" onSubmit={savePassword}>
              <Input
                label="Current password"
                type="password"
                value={oldPassword}
                onChange={(event) => setOldPassword(event.target.value)}
                autoComplete="current-password"
              />
              <Input
                label="New password"
                type="password"
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
                autoComplete="new-password"
              />
              <Input
                label="Confirm new password"
                type="password"
                value={confirmPassword}
                onChange={(event) => setConfirmPassword(event.target.value)}
                autoComplete="new-password"
              />
              {passwordError ? (
                <p role="alert" className="text-xs text-rust-deep">
                  {passwordError}
                </p>
              ) : null}
              <Button type="submit" disabled={changePassword.isPending}>
                {changePassword.isPending ? <Spinner /> : <KeyRound className="size-4" />}
                Update password
              </Button>
            </form>
          </Panel>
        </div>

        <div className="space-y-5">
          <Panel title="Email verification" description="Confirm the address on your account.">
            {user.is_verified ? (
              <div className="flex items-start gap-3 rounded-md border border-sage/30 bg-sage-soft px-3 py-3">
                <BadgeCheck className="mt-0.5 size-4 shrink-0 text-sage" aria-hidden="true" />
                <div>
                  <p className="text-sm font-medium text-sage">Verified</p>
                  <p className="mt-1 text-xs leading-relaxed text-ink-soft">
                    Your email is confirmed. Notifications and account recovery can use it.
                  </p>
                </div>
              </div>
            ) : otpToken ? (
              <form className="space-y-3" onSubmit={verifyCode}>
                <p className="text-xs leading-relaxed text-ink-soft">
                  Enter the six-digit code sent to {user.email}.
                </p>
                <Input
                  label="Verification code"
                  value={otp}
                  onChange={(event) => setOtp(event.target.value)}
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  placeholder="123456"
                />
                <div className="flex flex-wrap gap-2">
                  <Button type="submit" disabled={verifyOtp.isPending}>
                    {verifyOtp.isPending ? <Spinner /> : <Check className="size-4" />}
                    Verify email
                  </Button>
                  <Button
                    variant="quiet"
                    onClick={sendCode}
                    disabled={sendOtp.isPending}
                  >
                    Send a new code
                  </Button>
                </div>
              </form>
            ) : (
              <div>
                <p className="text-sm leading-relaxed text-ink-soft">
                  Verify your email to enable notifications and account recovery.
                </p>
                <Button className="mt-3" onClick={sendCode} disabled={sendOtp.isPending}>
                  {sendOtp.isPending ? <Spinner /> : <MailCheck className="size-4" />}
                  Send verification code
                </Button>
              </div>
            )}
          </Panel>

          <Panel
            title="Invite & referral"
            description="Sign-ups are invite-only. Anyone who joins through your link is referred by you."
          >
            {referral.isPending ? (
              <div className="flex items-center gap-2 text-xs text-ink-soft">
                <Spinner className="text-rust" />
                Preparing your invite link…
              </div>
            ) : referral.isError ? (
              <div>
                <p className="text-xs text-rust-deep">
                  {errorText(referral.error, "Could not prepare your invite link.")}
                </p>
                <Button
                  variant="quiet"
                  className="mt-3 h-8 text-xs"
                  onClick={() => referral.refetch()}
                >
                  Try again
                </Button>
              </div>
            ) : (
              <div className="space-y-3">
                <div>
                  <p className="text-[10px] font-medium uppercase tracking-wide text-ink-faint">
                    Invite link
                  </p>
                  <div className="mt-1 flex items-start gap-2">
                    <code className="min-w-0 flex-1 break-all rounded-md border border-line bg-paper px-3 py-2 font-mono text-[11px]">
                      {inviteLink}
                    </code>
                    <Button
                      variant="quiet"
                      className="h-9 shrink-0 px-2"
                      onClick={() => copy(inviteLink, "Invite link")}
                      aria-label="Copy invite link"
                      title="Copy invite link"
                    >
                      <Copy className="size-3.5" />
                    </Button>
                  </div>
                </div>

                <div>
                  <p className="text-[10px] font-medium uppercase tracking-wide text-ink-faint">
                    Referral token
                  </p>
                  <div className="mt-1 flex items-start gap-2">
                    <code className="min-w-0 flex-1 break-all rounded-md border border-line bg-paper px-3 py-2 font-mono text-[11px]">
                      {inviteToken}
                    </code>
                    <Button
                      variant="quiet"
                      className="h-9 shrink-0 px-2"
                      onClick={() => copy(inviteToken, "Referral token")}
                      aria-label="Copy referral token"
                      title="Copy referral token"
                    >
                      <Copy className="size-3.5" />
                    </Button>
                  </div>
                </div>

                <p className="text-[11px] leading-relaxed text-ink-faint">
                  The link opens the current sign-up page with the token filled in. Tokens
                  expire about two weeks after they are issued.
                </p>
              </div>
            )}
          </Panel>
        </div>
      </div>
    </div>
  );
}
