import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth/AuthContext';

export default function Nav() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  function handleLogout() {
    logout();
    navigate('/login', { replace: true });
  }

  return (
    <header className="nav">
      <div className="nav-inner">
        <Link to="/apis" className="brand">
          <span className="brand-mark">▟</span>
          <span className="brand-name">DevGate</span>
        </Link>
        <div className="nav-right">
          {user && <span className="nav-user">{user.email}</span>}
          <button type="button" className="btn btn-ghost" onClick={handleLogout}>
            Log out
          </button>
        </div>
      </div>
    </header>
  );
}
