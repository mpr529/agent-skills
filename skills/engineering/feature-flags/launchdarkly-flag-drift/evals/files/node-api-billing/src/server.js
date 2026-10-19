import express from 'express';
import { signupRouter } from './routes/signup.js';
import { completeCheckout } from './checkout.js';

const app = express();
app.use(express.json());
app.use(signupRouter);

app.post('/checkout', (req, res) => {
  res.json(completeCheckout(req.body));
});

app.listen(process.env.PORT || 3000);
