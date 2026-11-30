import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import { Eye, EyeOff, Sparkles } from 'lucide-react';
import { useAuth } from '@/lib/AuthContext';
import PageTransition from '../components/shared/PageTransition';

export default function Login() {
  const navigate = useNavigate();
  const { login, signup } = useAuth();

  const [isSignUp, setIsSignUp] = useState(false);
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);

    try {
      if (isSignUp) {
        if (!name.trim()) { setError('Name is required'); setLoading(false); return; }
        if (password.length < 8) { setError('Password must be at least 8 characters'); setLoading(false); return; }
        const data = await signup(name, email, password);
        navigate('/onboarding', { replace: true });
      } else {
        const data = await login(email, password);
        navigate('/dashboard', { replace: true });
      }
    } catch (err) {
      setError(err.message || 'Something went wrong');
    } finally {
      setLoading(false);
    }
  };

  return (
    <PageTransition>
      <div className="min-h-screen premium-bg flex items-center justify-center px-4 py-10 relative overflow-hidden">
        {/* Decorative floating glows */}
        <div className="floaty absolute rounded-full pointer-events-none" style={{ width: 360, height: 360, top: '-8%', left: '-6%', background: 'radial-gradient(circle, rgba(107,143,108,0.18), transparent 70%)', filter: 'blur(10px)' }} />
        <div className="floaty absolute rounded-full pointer-events-none" style={{ width: 420, height: 420, bottom: '-10%', right: '-8%', background: 'radial-gradient(circle, rgba(200,168,130,0.16), transparent 70%)', filter: 'blur(10px)', animationDelay: '2s' }} />

        <motion.div
          initial={{ opacity: 0, y: 24 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4 }}
          className="w-full relative z-10"
          style={{ maxWidth: 420 }}
        >
          {/* Logo */}
          <div className="text-center mb-8">
            <div className="inline-flex items-center justify-center mb-4 floaty" style={{ width: 56, height: 56, borderRadius: 18, background: 'linear-gradient(135deg, #3D5A3E 0%, #2C3E2D 100%)', boxShadow: '0 10px 24px -8px rgba(61,90,62,0.5)' }}>
              <Sparkles className="w-7 h-7 text-white" />
            </div>
            <h1 className="font-cormorant text-4xl font-semibold gradient-text">
              Glow-Up Advisor
            </h1>
            <p className="font-jost mt-2" style={{ fontSize: 14, color: '#5C6B5C' }}>
              {isSignUp ? 'Create your account' : 'Welcome back'}
            </p>
          </div>

          {/* Form */}
          <div className="glass-card" style={{ padding: 32 }}>
          <form onSubmit={handleSubmit} className="space-y-4">
            {isSignUp && (
              <div>
                <label className="block font-jost text-xs font-medium mb-1.5" style={{ color: '#5C6B5C' }}>
                  Full Name
                </label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Your name"
                  className="w-full px-4 py-3 rounded-[10px] font-jost text-sm border focus:outline-none focus:ring-2 focus:ring-[#3D5A3E]/30"
                  style={{ background: 'rgba(255,255,255,0.85)', borderColor: '#D6E2D6', color: '#1A1F1A' }}
                />
              </div>
            )}

            <div>
              <label className="block font-jost text-xs font-medium mb-1.5" style={{ color: '#5C6B5C' }}>
                Email
              </label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                required
                className="w-full px-4 py-3 rounded-[10px] font-jost text-sm border focus:outline-none focus:ring-2 focus:ring-[#3D5A3E]/30"
                style={{ background: 'rgba(255,255,255,0.85)', borderColor: '#D6E2D6', color: '#1A1F1A' }}
              />
            </div>

            <div>
              <label className="block font-jost text-xs font-medium mb-1.5" style={{ color: '#5C6B5C' }}>
                Password
              </label>
              <div className="relative">
                <input
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={isSignUp ? 'At least 8 characters' : 'Your password'}
                  required
                  className="w-full px-4 py-3 pr-11 rounded-[10px] font-jost text-sm border focus:outline-none focus:ring-2 focus:ring-[#3D5A3E]/30"
                  style={{ background: 'rgba(255,255,255,0.85)', borderColor: '#D6E2D6', color: '#1A1F1A' }}
                />
                <button
                  type="button"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  aria-pressed={showPassword}
                  onClick={() => setShowPassword((prev) => !prev)}
                  className="absolute right-3 top-1/2 -translate-y-1/2"
                  style={{ color: '#5C6B5C' }}
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            {error && (
              <p className="font-jost text-sm" style={{ color: '#c0392b' }}>{error}</p>
            )}

            <motion.button
              type="submit"
              disabled={loading}
              className="btn-premium w-full font-jost font-semibold tracking-[0.1em] uppercase text-xs text-white"
              style={{ padding: '14px 36px', opacity: loading ? 0.6 : 1 }}
              whileTap={{ scale: 0.98 }}
              transition={{ duration: 0.2 }}
            >
              {loading ? 'Please wait...' : isSignUp ? 'Create Account' : 'Log In'}
            </motion.button>
          </form>

          {/* Toggle */}
          <p className="text-center mt-6 font-jost text-sm" style={{ color: '#5C6B5C' }}>
            {isSignUp ? 'Already have an account?' : "Don't have an account?"}{' '}
            <button
              onClick={() => { setIsSignUp(!isSignUp); setError(''); }}
              className="font-semibold"
              style={{ color: '#3D5A3E' }}
            >
              {isSignUp ? 'Log In' : 'Sign Up'}
            </button>
          </p>
          </div>
        </motion.div>
      </div>
    </PageTransition>
  );
}
