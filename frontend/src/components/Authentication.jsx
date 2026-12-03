import React, { useEffect, useState } from 'react';

import client, { setAccessToken } from '../api';

const ROLES = ['admin', 'operator', 'approver', 'auditor'];

export function SignIn({ onAuthenticated }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setError('');
    setSubmitting(true);

    try {
      const response = await client.post('/auth/login', { username, password });
      setAccessToken(response.data.access_token);
      onAuthenticated(response.data.user);
    } catch (requestError) {
      setError(requestError.response?.data?.detail || 'Unable to sign in. Please try again.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="auth-screen">
      <form className="auth-card" onSubmit={submit}>
        <div className="auth-brand">ASVRF</div>
        <h1>Sign in</h1>
        <p className="muted-text">Use your organization account to access the forensic workspace.</p>
        {error && <p className="module-error" role="alert">{error}</p>}
        <label className="auth-field">
          <span>Username</span>
          <input
            autoComplete="username"
            className="form-control"
            onChange={(event) => setUsername(event.target.value)}
            required
            value={username}
          />
        </label>
        <label className="auth-field">
          <span>Password</span>
          <input
            autoComplete="current-password"
            className="form-control"
            onChange={(event) => setPassword(event.target.value)}
            required
            type="password"
            value={password}
          />
        </label>
        <button className="button button-primary auth-submit" disabled={submitting} type="submit">
          {submitting ? 'Signing in…' : 'Sign in'}
        </button>
      </form>
    </main>
  );
}

export function ChangePassword() {
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setMessage('');
    setError('');
    setSubmitting(true);
    try {
      await client.post('/auth/password', {
        current_password: currentPassword,
        new_password: newPassword,
      });
      setAccessToken(null);
      window.dispatchEvent(new Event('asvrf:unauthorized'));
      setMessage('Password changed. Sign in again with your new password.');
    } catch (requestError) {
      setError(requestError.response?.data?.detail || 'Unable to change the password.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="workspace-panel">
      <div className="panel-heading">
        <div>
          <h2>Change Password</h2>
          <p className="muted-text">Use at least 14 characters. Changing it signs out other sessions.</p>
        </div>
      </div>
      {message && <p className="auth-success" role="status">{message}</p>}
      {error && <p className="module-error" role="alert">{error}</p>}
      <form className="auth-form-grid" onSubmit={submit}>
        <label className="auth-field">
          <span>Current password</span>
          <input
            autoComplete="current-password"
            className="form-control"
            onChange={(event) => setCurrentPassword(event.target.value)}
            required
            type="password"
            value={currentPassword}
          />
        </label>
        <label className="auth-field">
          <span>New password</span>
          <input
            autoComplete="new-password"
            className="form-control"
            minLength={14}
            onChange={(event) => setNewPassword(event.target.value)}
            required
            type="password"
            value={newPassword}
          />
        </label>
        <button className="button button-primary" disabled={submitting} type="submit">
          Change password
        </button>
      </form>
    </section>
  );
}

export function UserManagement() {
  const [users, setUsers] = useState([]);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState('operator');
  const [resetPasswords, setResetPasswords] = useState({});
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  async function loadUsers() {
    setError('');
    try {
      const response = await client.get('/auth/users');
      setUsers(response.data);
    } catch (requestError) {
      setError(requestError.response?.data?.detail || 'Unable to retrieve accounts.');
    }
  }

  useEffect(() => {
    loadUsers();
  }, []);

  async function createUser(event) {
    event.preventDefault();
    setMessage('');
    setError('');
    try {
      await client.post('/auth/users', { username, password, role });
      setUsername('');
      setPassword('');
      setRole('operator');
      setMessage('Account created.');
      await loadUsers();
    } catch (requestError) {
      setError(requestError.response?.data?.detail || 'Unable to create the account.');
    }
  }

  async function updateUser(user, changes) {
    setMessage('');
    setError('');
    try {
      await client.patch(`/auth/users/${user.id}`, changes);
      setMessage(`Updated ${user.username}.`);
      await loadUsers();
    } catch (requestError) {
      setError(requestError.response?.data?.detail || 'Unable to update the account.');
    }
  }

  async function resetPassword(user) {
    const newPassword = resetPasswords[user.id] || '';
    setMessage('');
    setError('');
    try {
      await client.post(`/auth/users/${user.id}/password`, { password: newPassword });
      setResetPasswords((current) => ({ ...current, [user.id]: '' }));
      setMessage(`Password reset for ${user.username}.`);
    } catch (requestError) {
      setError(requestError.response?.data?.detail || 'Unable to reset the password.');
    }
  }

  return (
    <section className="workspace-panel">
      <div className="panel-heading">
        <div>
          <h2>Account Management</h2>
          <p className="muted-text">Create accounts, assign roles, disable access, and reset passwords.</p>
        </div>
        <span className="status-pill">Administrator</span>
      </div>
      {message && <p className="auth-success" role="status">{message}</p>}
      {error && <p className="module-error" role="alert">{error}</p>}

      <form className="auth-form-grid user-create-form" onSubmit={createUser}>
        <label className="auth-field">
          <span>Username</span>
          <input
            autoComplete="off"
            className="form-control"
            minLength={3}
            onChange={(event) => setUsername(event.target.value)}
            pattern="[A-Za-z0-9._-]{3,64}"
            required
            value={username}
          />
        </label>
        <label className="auth-field">
          <span>Temporary password (14+ characters)</span>
          <input
            autoComplete="new-password"
            className="form-control"
            minLength={14}
            onChange={(event) => setPassword(event.target.value)}
            required
            type="password"
            value={password}
          />
        </label>
        <label className="auth-field">
          <span>Role</span>
          <select className="form-control" onChange={(event) => setRole(event.target.value)} value={role}>
            {ROLES.map((option) => <option key={option} value={option}>{option}</option>)}
          </select>
        </label>
        <button className="button button-primary" type="submit">Create account</button>
      </form>

      <div className="user-list">
        {users.map((user) => (
          <article className="user-row" key={user.id}>
            <div className="user-row-heading">
              <strong>{user.username}</strong>
              <span className={`status-pill${user.is_active ? '' : ' status-pill-muted'}`}>
                {user.is_active ? 'Active' : 'Disabled'}
              </span>
            </div>
            <div className="user-row-controls">
              <label className="auth-field">
                <span>Role</span>
                <select
                  aria-label={`Role for ${user.username}`}
                  className="form-control"
                  onChange={(event) => updateUser(user, { role: event.target.value })}
                  value={user.role}
                >
                  {ROLES.map((option) => <option key={option} value={option}>{option}</option>)}
                </select>
              </label>
              <button
                className="button button-secondary"
                onClick={() => updateUser(user, { is_active: !user.is_active })}
                type="button"
              >
                {user.is_active ? 'Disable account' : 'Enable account'}
              </button>
            </div>
            <div className="user-row-controls">
              <label className="auth-field">
                <span>Reset password</span>
                <input
                  autoComplete="new-password"
                  className="form-control"
                  minLength={14}
                  onChange={(event) => setResetPasswords((current) => (
                    { ...current, [user.id]: event.target.value }
                  ))}
                  type="password"
                  value={resetPasswords[user.id] || ''}
                />
              </label>
              <button
                className="button button-secondary"
                disabled={(resetPasswords[user.id] || '').length < 14}
                onClick={() => resetPassword(user)}
                type="button"
              >
                Reset password
              </button>
            </div>
          </article>
        ))}
        {users.length === 0 && !error && <p className="muted-text">No accounts are available.</p>}
      </div>
    </section>
  );
}
