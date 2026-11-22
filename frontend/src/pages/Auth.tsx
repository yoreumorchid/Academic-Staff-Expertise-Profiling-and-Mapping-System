/**
 * Auth pages: login, register, forgot password, reset password.
 * Light-mode design tokens (DESIGN.md Light Mode Neutrals).
 */
import { FormEvent, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, extractApiError, extractFieldErrors } from "../api/client";
import { useAuthStore } from "../store/auth";
import type {
  CurrentUser,
  PortfolioType,
  TokenResponse,
  UserRole,
} from "../types";

function AuthShell({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-bg-marketing px-4">
      <div className="w-full max-w-md">
        <div className="mb-8 text-center">
          <h1 className="text-display font-signature text-brand-green">
            Expertise Insight
          </h1>
        </div>
        <div className="card">
          <h2 className="mb-6 text-heading-3 font-announce text-text-primary">
            {title}
          </h2>
          {children}
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Validation helpers
// ---------------------------------------------------------------------------

const UM_EMAIL_PATTERN = /^[A-Za-z0-9._%+-]+@(um\.edu\.my|siswa\.um\.edu\.my)$/;
const PASSWORD_PATTERN =
  /^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[!@#$%^&*()_+\-=\[\]{};':"\\|,.<>/?`~]).{8,16}$/;
const PHONE_NUMBER_PATTERN = /^\+?[0-9][0-9 ()-]{6,30}[0-9]$/;

function validateUmEmail(value: string): string | null {
  return UM_EMAIL_PATTERN.test(value.trim())
    ? null
    : "UM Email must end with @um.edu.my";
}

function validatePassword(value: string): string | null {
  return PASSWORD_PATTERN.test(value)
    ? null
    : "Password must be 8-16 characters and include upper case, lower case, a digit, and a special character.";
}

const DEPARTMENTS = ["Artificial Intelligence", "Computer System & Technology", "Information System", "Software Engineering", "Multimedia Computing", "Data Science"];
function validateDepartment(value: string): string | null {
  return DEPARTMENTS.includes(value) ? null : "Select a department.";
}

export function PasswordRequirements({ value }: { value: string }) {
  const checks: [string, boolean][] = [
    ["8–16 characters", value.length >= 8 && value.length <= 16],
    ["Uppercase letter", /[A-Z]/.test(value)],
    ["Lowercase letter", /[a-z]/.test(value)],
    ["Number", /\d/.test(value)],
    ["Special character", /[!@#$%^&*()_+\-=\[\]{};':"\\|,.<>/?`~]/.test(value)],
  ];
  return <ul className="mt-2 list-none space-y-1 text-caption" aria-label="Password requirements">
    {checks.map(([label, met]) => <li key={label} className={met ? "text-green-700" : "text-text-tertiary"}><span aria-hidden="true" className="mr-2 inline-block w-4 font-bold">{met ? "✓" : "×"}</span>{label}<span className="sr-only">{met ? ", met" : ", not met"}</span></li>)}
  </ul>;
}

export function FieldError({ id, message }: { id: string; message?: string }) {
  return message ? <p id={id} role="alert" className="mt-1 text-caption text-status-red">{message}</p> : null;
}

function validatePhoneNumber(value: string): string | null {
  return PHONE_NUMBER_PATTERN.test(value.trim())
    ? null
    : "Phone number must use 8-32 characters: digits, spaces, parentheses, hyphens, and an optional leading +.";
}

function validateName(value: string, field: string): string | null {
  const trimmed = value.trim();
  if (trimmed.length < 1 || trimmed.length > 80) {
    return field + " must be 1-80 characters.";
  }
  return null;
}

// ---------------------------------------------------------------------------
// Login
// ---------------------------------------------------------------------------

export function LoginPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const login = useAuthStore((s) => s.login);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const { data } = await api.post<TokenResponse>("/auth/login", {
        email,
        password,
      });
      login(data.access_token, data.user, data.sync_job_id);
      const next =
        params.get("next") ??
        (data.user.role === "faculty_administrator"
          ? "/admin"
          : "/staff/profile");
      navigate(next, { replace: true });
    } catch (err) {
      setError(extractApiError(err, "Invalid email or password."));
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthShell title="Log in">
      <form onSubmit={onSubmit} className="space-y-4">
        <div>
          <label className="label" htmlFor="email">
            UM Email
          </label>
          <input
            id="email"
            type="email"
            className="input"
            placeholder="staffname@um.edu.my"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            autoComplete="email"
          />
        </div>
        <div>
          <label className="label" htmlFor="password">
            Password
          </label>
          <input
            id="password"
            type="password"
            className="input"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            autoComplete="current-password"
          />
        </div>
        {error && (
          <div className="rounded-comfy border border-border-primary bg-bg-surface p-3 text-caption text-text-secondary">
            {error}
          </div>
        )}
        <button type="submit" className="btn-primary w-full" disabled={loading}>
          {loading ? "Logging in..." : "Log in"}
        </button>
        <div className="flex justify-between text-caption">
          <Link to="/register" className="text-brand-green hover:text-brand-green-hover">
            Create account
          </Link>
          <Link
            to="/forgot-password"
            className="text-brand-green hover:text-brand-green-hover"
          >
            Forgot password?
          </Link>
        </div>
      </form>
    </AuthShell>
  );
}

// ---------------------------------------------------------------------------
// Register
// ---------------------------------------------------------------------------

const PORTFOLIO_OPTIONS: { label: string; value: PortfolioType }[] = [
  { label: "Faculty Manager (HR)", value: "faculty_manager" },
  { label: "Head of Department (HoD)", value: "head_of_department" },
  { label: "Deputy Dean (Research)", value: "deputy_dean_research" },
  { label: "Deputy Dean (UG/PG)", value: "deputy_dean_ugpg" },
];

export function RegisterPage() {
  const navigate = useNavigate();
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<UserRole>("academic_staff");
  const [department, setDepartment] = useState("");
  const [phoneNumber, setPhoneNumber] = useState("");
  const [orcidId, setOrcidId] = useState("");
  const [portfolio, setPortfolio] = useState<PortfolioType>("faculty_manager");
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [success, setSuccess] = useState(false);
  const [loading, setLoading] = useState(false);

  const fullName = useMemo(
    () => (firstName.trim() + " " + lastName.trim()).trim().toUpperCase(),
    [firstName, lastName],
  );

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);

    const errors: Record<string, string> = {};
    const check = (field: string, message: string | null) => { if (message) errors[field] = message; };
    check("first_name", validateName(firstName, "First name"));
    check("last_name", validateName(lastName, "Last name"));
    check("email", validateUmEmail(email));
    check("password", validatePassword(password));
    if (role === "academic_staff" || orcidId) {
      check("department", validateDepartment(department));
      check("phone_number", validatePhoneNumber(phoneNumber));
      if (!/^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$/.test(orcidId)) errors.orcid_id = "Enter an ORCID in the format 0000-0000-0000-0000.";
    }
    setFieldErrors(errors);
    if (Object.keys(errors).length) return;

    setLoading(true);
    try {
      const payload: Record<string, unknown> = {
        full_name: fullName,
        email: email.trim().toLowerCase(),
        password,
        role,
      };
      if (role === "academic_staff") {
        payload.department = department.trim();
        payload.phone_number = phoneNumber.trim();
        payload.orcid_id = orcidId;
      } else {
        payload.portfolio = portfolio;
        if (orcidId) {
          payload.orcid_id = orcidId;
          if (department) payload.department = department.trim();
          payload.phone_number = phoneNumber.trim();
        }
      }
      await api.post("/auth/register", payload);
      setSuccess(true);
      setTimeout(() => navigate("/login", { replace: true }), 2500);
    } catch (err) {
      const fields = extractFieldErrors(err);
      if (Object.keys(fields).length) setFieldErrors(fields);
      else setError(extractApiError(err, "Registration failed. Please try again."));
    } finally {
      setLoading(false);
    }
  }

  if (success) {
    return (
      <AuthShell title="Registration submitted">
        <p className="text-small text-text-secondary">
          You will receive an email at <strong>{email}</strong> once a Faculty
          Manager reviews your request. Redirecting to the login page...
        </p>
      </AuthShell>
    );
  }

  return (
    <AuthShell title="Create an account">
      <form noValidate onSubmit={onSubmit} className="space-y-4">
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="label" htmlFor="first_name">
              First name
            </label>
            <input
              id="first_name"
              type="text"
              aria-invalid={Boolean(fieldErrors.first_name)} aria-describedby="first_name-error" className="input"
              value={firstName}
              onChange={(e) => setFirstName(e.target.value)}
              required
            />
              <FieldError id="first_name-error" message={fieldErrors.first_name} />
          </div>
          <div>
            <label className="label" htmlFor="last_name">
              Last name
            </label>
            <input
              id="last_name"
              type="text"
              aria-invalid={Boolean(fieldErrors.last_name)} aria-describedby="last_name-error" className="input"
              value={lastName}
              onChange={(e) => setLastName(e.target.value)}
              required
            />
              <FieldError id="last_name-error" message={fieldErrors.last_name} />
          </div>
        </div>
        <div>
          <label className="label" htmlFor="email">
            UM Email
          </label>
          <input
            id="email"
            type="email"
            aria-invalid={Boolean(fieldErrors.email)} aria-describedby="email-error" className="input"
            placeholder="staffname@um.edu.my"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
              <FieldError id="email-error" message={fieldErrors.email} />
        </div>
        <div>
          <label className="label" htmlFor="password">
            Password
          </label>
          <input
            id="password"
            type="password"
            aria-invalid={Boolean(fieldErrors.password)} aria-describedby="password-error" className="input"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            minLength={8}
            maxLength={16}
            required
          />
              <FieldError id="password-error" message={fieldErrors.password} />
          <PasswordRequirements value={password} />
        </div>
        <div>
          <label className="label">Role</label>
          <div className="flex gap-2">
            {(["academic_staff", "faculty_administrator"] as UserRole[]).map((r) => (
              <button
                key={r}
                type="button"
                onClick={() => setRole(r)}
                className={[
                  "flex-1 rounded-comfy border px-3 py-2 text-small font-signature transition-colors",
                  role === r
                    ? "border-brand-green bg-bg-secondary text-text-primary"
                    : "border-border-primary bg-white text-text-secondary hover:bg-bg-surface",
                ].join(" ")}
              >
                {r === "academic_staff" ? "Academic Staff" : "Faculty Administrator"}
              </button>
            ))}
          </div>
        </div>

        {role === "academic_staff" && (
          <>
            <div>
              <label className="label" htmlFor="department">
                Department
              </label>
              <select id="department" aria-invalid={Boolean(fieldErrors.department)} aria-describedby="department-error" className="input" value={department} onChange={(e) => setDepartment(e.target.value)} required>
                  <option value="">Select Department</option>
                  {DEPARTMENTS.map((name) => <option key={name} value={name}>{name}</option>)}
                </select>
              <FieldError id="department-error" message={fieldErrors.department} />
            </div>
            <div>
              <label className="label" htmlFor="phone_number">
                Phone number
              </label>
              <input
                id="phone_number"
                type="tel"
                aria-invalid={Boolean(fieldErrors.phone_number)} aria-describedby="phone_number-error" className="input"
                placeholder="+60 12-345 6789"
                value={phoneNumber}
                onChange={(e) => setPhoneNumber(e.target.value)}
                minLength={8}
                maxLength={32}
                autoComplete="tel"
                required
              />
              <FieldError id="phone_number-error" message={fieldErrors.phone_number} />
            </div>
            <div>
              <label className="label" htmlFor="orcid">
                ORCID ID
              </label>
              <input
                id="orcid"
                type="text"
                aria-invalid={Boolean(fieldErrors.orcid_id)} aria-describedby="orcid-error" className="input"
                value={orcidId}
                onChange={(e) => setOrcidId(e.target.value)}
                pattern="^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$"
                required
              />
              <FieldError id="orcid-error" message={fieldErrors.orcid_id} />
            </div>
          </>
        )}

        {role === "faculty_administrator" && (
          <>
            <div>
              <label className="label" htmlFor="portfolio">
                Portfolio
              </label>
              <select
                id="portfolio"
                aria-invalid={Boolean(fieldErrors.portfolio)} aria-describedby="portfolio-error" className="input"
                value={portfolio}
                onChange={(e) => setPortfolio(e.target.value as PortfolioType)}
              >
                {PORTFOLIO_OPTIONS.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
              <FieldError id="portfolio-error" message={fieldErrors.portfolio} />
            </div>
            <div>
              <label className="label" htmlFor="orcid_optional">
                ORCID ID (Fill in if you also have academic publications)
              </label>
              <input
                id="orcid_optional"
                type="text"
                aria-invalid={Boolean(fieldErrors.orcid_id)} aria-describedby="orcid_optional-error" className="input"
                value={orcidId}
                onChange={(e) => setOrcidId(e.target.value)}
                pattern="^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$"
              />
              <FieldError id="orcid_optional-error" message={fieldErrors.orcid_id} />
            </div>
            {orcidId && (
              <>
                <div>
                  <label className="label" htmlFor="department_optional">
                    Department (required when ORCID provided)
                  </label>
                  <select id="department_optional" aria-invalid={Boolean(fieldErrors.department)} aria-describedby="department_optional-error" className="input" value={department} onChange={(e) => setDepartment(e.target.value)} required>
                  <option value="">Select Department</option>
                  {DEPARTMENTS.map((name) => <option key={name} value={name}>{name}</option>)}
                </select>
              <FieldError id="department_optional-error" message={fieldErrors.department} />
                </div>
                <div>
                  <label className="label" htmlFor="phone_number_optional">
                    Phone number (required when ORCID provided)
                  </label>
                  <input
                    id="phone_number_optional"
                    type="tel"
                    aria-invalid={Boolean(fieldErrors.phone_number)} aria-describedby="phone_number_optional-error" className="input"
                    placeholder="+60 12-345 6789"
                    value={phoneNumber}
                    onChange={(e) => setPhoneNumber(e.target.value)}
                    minLength={8}
                    maxLength={32}
                    autoComplete="tel"
                    required
                  />
              <FieldError id="phone_number_optional-error" message={fieldErrors.phone_number} />
                </div>
              </>
            )}
          </>
        )}

        {error && (
          <div className="rounded-comfy border border-status-red bg-white p-3 text-caption text-status-red">
            {error}
          </div>
        )}
        <button type="submit" className="btn-primary w-full" disabled={loading}>
          {loading ? "Submitting..." : "Submit Registration"}
        </button>
        <p className="text-center text-caption text-text-tertiary">
          Already have an account?{" "}
          <Link to="/login" className="text-brand-green hover:text-brand-green-hover">
            Log in
          </Link>
        </p>
      </form>
    </AuthShell>
  );
}

// ---------------------------------------------------------------------------
// Forgot password
// ---------------------------------------------------------------------------

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const [loading, setLoading] = useState(false);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await api.post("/auth/forgot-password", { email });
      setSuccess(true);
    } catch (err) {
      setError(extractApiError(err, "Could not initiate reset."));
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthShell title="Reset password">
      {success ? (
        <p className="text-small text-text-secondary">
          If <strong>{email}</strong> is registered, a reset link has been
          dispatched to your UM inbox.
        </p>
      ) : (
        <form onSubmit={onSubmit} className="space-y-4">
          <div>
            <label className="label" htmlFor="email">
              UM Email
            </label>
            <input
              id="email"
              type="email"
              className="input"
              placeholder="staffname@um.edu.my"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            /><FieldError id="email-error" message={error ?? undefined} />
          </div>
          <button type="submit" className="btn-primary w-full" disabled={loading}>
            {loading ? "Sending..." : "Send reset link"}
          </button>
          <p className="text-center text-caption text-text-tertiary">
            <Link to="/login" className="text-brand-green hover:text-brand-green-hover">
              Back to log in
            </Link>
          </p>
        </form>
      )}
    </AuthShell>
  );
}

// ---------------------------------------------------------------------------
// Reset password
// ---------------------------------------------------------------------------

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const token = params.get("token") ?? "";
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setFieldErrors({});
    if (newPassword !== confirmPassword) {
      setFieldErrors({ confirm_password: "Password confirmation does not match." });
      return;
    }
    const pwErr = validatePassword(newPassword);
    if (pwErr) return setFieldErrors({ new_password: pwErr });
    setLoading(true);
    try {
      await api.post("/auth/reset-password", {
        token,
        new_password: newPassword,
        confirm_password: confirmPassword,
      });
      navigate("/login", { replace: true });
    } catch (err) {
      const fields = extractFieldErrors(err);
      if (Object.keys(fields).length) setFieldErrors(fields);
      else setError(extractApiError(err, "Reset failed."));
    } finally {
      setLoading(false);
    }
  }

  if (!token) {
    return (
      <AuthShell title="Invalid link">
        <p className="text-small text-text-secondary">
          The reset link is missing required parameters. Please request a new
          one from the forgot-password page.
        </p>
      </AuthShell>
    );
  }

  return (
    <AuthShell title="Set a new password">
      <form noValidate onSubmit={onSubmit} className="space-y-4">
        <div>
          <label className="label" htmlFor="new_password">
            New password
          </label>
          <input
            id="new_password"
            type="password"
            aria-invalid={Boolean(fieldErrors.new_password)} aria-describedby="new_password-error" className="input"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            minLength={8}
            maxLength={16}
            required
          /><FieldError id="new_password-error" message={fieldErrors.new_password} />
          <PasswordRequirements value={newPassword} />
        </div>
        <div>
          <label className="label" htmlFor="confirm_password">
            Confirm new password
          </label>
          <input
            id="confirm_password"
            type="password"
            aria-invalid={Boolean(fieldErrors.confirm_password)} aria-describedby="confirm_password-error" className="input"
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            minLength={8}
            maxLength={16}
            required
          /><FieldError id="confirm_password-error" message={fieldErrors.confirm_password} />
        </div>
        {error && (
          <div className="rounded-comfy border border-status-red bg-white p-3 text-caption text-status-red">
            {error}
          </div>
        )}
        <button type="submit" className="btn-primary w-full" disabled={loading}>
          {loading ? "Updating..." : "Update password"}
        </button>
      </form>
    </AuthShell>
  );
}

export type { CurrentUser };
