#ifndef TESTGENIUS_FAKE_GTEST_H_
#define TESTGENIUS_FAKE_GTEST_H_

#include <cmath>
#include <exception>
#include <functional>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace testing {

struct TestCase {
    std::string suite;
    std::string name;
    std::function<void()> fn;
};

inline std::vector<TestCase>& Registry() {
    static std::vector<TestCase> tests;
    return tests;
}

inline int& FailureCount() {
    static int n = 0;
    return n;
}

inline std::string JoinMessage(const char* file, int line, const std::string& msg) {
    std::ostringstream oss;
    oss << file << ":" << line << ": " << msg;
    return oss.str();
}

inline void AddFailure(const char* file, int line, const std::string& msg) {
    ++FailureCount();
    std::cerr << "[FAILED] " << JoinMessage(file, line, msg) << "\n";
}

inline int RegisterTest(const char* suite, const char* name, std::function<void()> fn) {
    Registry().push_back(TestCase{suite, name, std::move(fn)});
    return 0;
}

inline int InitGoogleTest(int* /*argc*/, char** /*argv*/) {
    return 0;
}

inline int RUN_ALL_TESTS() {
    int before = FailureCount();
    for (const auto& t : Registry()) {
        try {
            t.fn();
        } catch (const std::exception& e) {
            AddFailure(__FILE__, __LINE__, std::string("uncaught exception: ") + e.what());
        } catch (...) {
            AddFailure(__FILE__, __LINE__, "uncaught non-std exception");
        }
    }
    int failed = FailureCount() - before;
    std::cout << "[SUMMARY] total=" << Registry().size()
              << " failed=" << failed << "\n";
    return failed == 0 ? 0 : 1;
}

template <typename A, typename B>
inline bool Eq(const A& a, const B& b) {
    return a == b;
}

template <typename A, typename B>
inline bool Ne(const A& a, const B& b) {
    return a != b;
}

template <typename A, typename B>
inline bool Lt(const A& a, const B& b) {
    return a < b;
}

template <typename A, typename B>
inline bool Le(const A& a, const B& b) {
    return a <= b;
}

template <typename A, typename B>
inline bool Gt(const A& a, const B& b) {
    return a > b;
}

template <typename A, typename B>
inline bool Ge(const A& a, const B& b) {
    return a >= b;
}

template <typename A, typename B, typename C>
inline bool Near(const A& a, const B& b, const C& tol) {
    return std::fabs(static_cast<double>(a - b)) <= static_cast<double>(tol);
}

template <typename Exc, typename Fn>
inline bool Throws(Fn&& fn) {
    try {
        fn();
    } catch (const Exc&) {
        return true;
    } catch (...) {
        return false;
    }
    return false;
}

template <typename Fn>
inline bool NoThrow(Fn&& fn) {
    try {
        fn();
    } catch (...) {
        return false;
    }
    return true;
}

}  // namespace testing

#define TEST(SUITE, NAME)                                                      \
    static void SUITE##_##NAME##_impl();                                       \
    static int SUITE##_##NAME##_registered =                                   \
        ::testing::RegisterTest(#SUITE, #NAME, SUITE##_##NAME##_impl);         \
    static void SUITE##_##NAME##_impl()

#define TEST_F(SUITE, NAME) TEST(SUITE, NAME)
#define TEST_P(SUITE, NAME) TEST(SUITE, NAME)
#define TYPED_TEST(SUITE, NAME) TEST(SUITE, NAME)

#define EXPECT_TRUE(X) do { if (!(X)) ::testing::AddFailure(__FILE__, __LINE__, "EXPECT_TRUE(" #X ")"); } while (0)
#define EXPECT_FALSE(X) do { if ((X)) ::testing::AddFailure(__FILE__, __LINE__, "EXPECT_FALSE(" #X ")"); } while (0)
#define EXPECT_EQ(A, B) do { if (!::testing::Eq((A), (B))) ::testing::AddFailure(__FILE__, __LINE__, "EXPECT_EQ(" #A ", " #B ")"); } while (0)
#define EXPECT_NE(A, B) do { if (!::testing::Ne((A), (B))) ::testing::AddFailure(__FILE__, __LINE__, "EXPECT_NE(" #A ", " #B ")"); } while (0)
#define EXPECT_LT(A, B) do { if (!::testing::Lt((A), (B))) ::testing::AddFailure(__FILE__, __LINE__, "EXPECT_LT(" #A ", " #B ")"); } while (0)
#define EXPECT_LE(A, B) do { if (!::testing::Le((A), (B))) ::testing::AddFailure(__FILE__, __LINE__, "EXPECT_LE(" #A ", " #B ")"); } while (0)
#define EXPECT_GT(A, B) do { if (!::testing::Gt((A), (B))) ::testing::AddFailure(__FILE__, __LINE__, "EXPECT_GT(" #A ", " #B ")"); } while (0)
#define EXPECT_GE(A, B) do { if (!::testing::Ge((A), (B))) ::testing::AddFailure(__FILE__, __LINE__, "EXPECT_GE(" #A ", " #B ")"); } while (0)
#define EXPECT_NEAR(A, B, T) do { if (!::testing::Near((A), (B), (T))) ::testing::AddFailure(__FILE__, __LINE__, "EXPECT_NEAR(" #A ", " #B ", " #T ")"); } while (0)
#define EXPECT_THROW(EXPR, EXC) do { if (!::testing::Throws<EXC>([&](){ (void)(EXPR); })) ::testing::AddFailure(__FILE__, __LINE__, "EXPECT_THROW(" #EXPR ", " #EXC ")"); } while (0)
#define EXPECT_NO_THROW(EXPR) do { if (!::testing::NoThrow([&](){ (void)(EXPR); })) ::testing::AddFailure(__FILE__, __LINE__, "EXPECT_NO_THROW(" #EXPR ")"); } while (0)
#define EXPECT_FLOAT_EQ(A, B) EXPECT_NEAR((A), (B), 1e-5f)
#define EXPECT_DOUBLE_EQ(A, B) EXPECT_NEAR((A), (B), 1e-12)

#define ASSERT_TRUE EXPECT_TRUE
#define ASSERT_FALSE EXPECT_FALSE
#define ASSERT_EQ EXPECT_EQ
#define ASSERT_NE EXPECT_NE
#define ASSERT_LT EXPECT_LT
#define ASSERT_LE EXPECT_LE
#define ASSERT_GT EXPECT_GT
#define ASSERT_GE EXPECT_GE
#define ASSERT_NEAR EXPECT_NEAR
#define ASSERT_THROW EXPECT_THROW
#define ASSERT_NO_THROW EXPECT_NO_THROW

#endif  // TESTGENIUS_FAKE_GTEST_H_
