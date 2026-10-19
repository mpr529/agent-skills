import { Router } from 'express';

export const signupRouter = Router();

signupRouter.post('/signup', (req, res) => {
  const { email } = req.body;
  res.status(201).json({ email });
});
