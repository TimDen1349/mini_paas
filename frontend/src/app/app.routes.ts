import { Routes } from '@angular/router';
import { authGuard } from './guards/auth.guard';

export const routes: Routes = [
  { path: '', redirectTo: 'dashboard', pathMatch: 'full' },
  { path: 'login', loadComponent: () => import('./components/login/login').then(m => m.LoginComponent) },
  { path: 'register', loadComponent: () => import('./components/register/register').then(m => m.RegisterComponent) },
  { 
    path: 'dashboard', 
    canActivate: [authGuard],
    loadComponent: () => import('./components/dashboard/dashboard').then(m => m.DashboardComponent) 
  },
  { 
    path: 'tasks/new', 
    canActivate: [authGuard],
    loadComponent: () => import('./components/task-form/task-form').then(m => m.TaskFormComponent) 
  },
  { path: '**', redirectTo: 'dashboard' }
];