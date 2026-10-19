import express from 'express';
import { signupRouter } from './routes/signup.js';

const app = express();
app.use(express.json());
app.use(signupRouter);

app.listen(process.env.PORT || 3000);
