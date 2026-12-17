// login.component.ts
import { Component, inject } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { AuthService } from '../../services/auth.service';
import { Router, RouterLink, ActivatedRoute } from '@angular/router';

@Component({
  selector: 'app-login',
  standalone: true,
  imports: [ReactiveFormsModule, RouterLink],
  templateUrl: './login.html',
  styleUrl: './login.css',
})
export class LoginComponent {
  private fb = inject(FormBuilder);
  private authService = inject(AuthService);
  private router = inject(Router);
  private route = inject(ActivatedRoute);

  // Проверяем, есть ли предупреждение в URL (пытался зайти без входа)
  warning = this.route.snapshot.queryParamMap.get('warning');

  form = this.fb.nonNullable.group({
  username: ['', [Validators.required, Validators.maxLength(30)]],
  password: ['', [Validators.required, Validators.maxLength(128)]],
});

  submit() {
    if (this.form.invalid) return;
    this.authService.login(this.form.getRawValue()).subscribe({
      next: () => this.router.navigate(['/dashboard']),
      error: (err) => alert('Ошибка входа: неверный логин или пароль'),
    });
  }
}