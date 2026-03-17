// simple_math.h - 简单数学函数，用于测试 TestGenius C++ 流水线
#pragma once

namespace math {

/// 两数相加
inline int add(int a, int b) {
    return a + b;
}

/// 两数相乘
inline int multiply(int a, int b) {
    return a * b;
}

/// 安全除法（除零返回0）
inline double safe_divide(double a, double b) {
    if (b == 0.0) return 0.0;
    return a / b;
}

/// 阶乘
inline long factorial(int n) {
    if (n <= 1) return 1;
    long result = 1;
    for (int i = 2; i <= n; ++i) {
        result *= i;
    }
    return result;
}

/// 斐波那契数列
inline int fibonacci(int n) {
    if (n <= 0) return 0;
    if (n == 1) return 1;
    int a = 0, b = 1;
    for (int i = 2; i <= n; ++i) {
        int tmp = a + b;
        a = b;
        b = tmp;
    }
    return b;
}

} // namespace math
