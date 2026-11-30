import React from 'react';
import { Link } from 'react-router-dom';
import { motion } from 'framer-motion';
import AnimatedSection from '../shared/AnimatedSection';

export default function CTASection() {
  return (
    <section className="premium-bg py-28 px-6">
      <div className="max-w-2xl mx-auto text-center">
        <AnimatedSection>
          <div className="glass-card" style={{ padding: '48px 32px' }}>
            <p className="font-jost font-medium uppercase mb-5" style={{ fontSize: 11, letterSpacing: '0.18em', color: '#9AAA9A' }}>
              Start Today
            </p>
            <h2 className="font-cormorant font-semibold gradient-text mb-5" style={{ fontSize: 40, lineHeight: 1.2 }}>
              Your Glow Journey Starts Now
            </h2>
            <p className="font-jost mb-10" style={{ fontSize: 15, color: '#5C6B5C', lineHeight: 1.85 }}>
              Join thousands who have transformed their skin with personalized AI-powered guidance.
            </p>
            <Link to="/login">
              <motion.button
                className="btn-premium font-jost font-semibold tracking-[0.1em] uppercase text-xs text-white"
                style={{ padding: '14px 36px' }}
                whileTap={{ scale: 0.98 }}
                transition={{ duration: 0.2 }}
              >
                Get My Personalized Routine
              </motion.button>
            </Link>
          </div>
        </AnimatedSection>
      </div>
    </section>
  );
}